from dataclasses import dataclass
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import CourseOffering
from audit_logs.models import AuditEvent
from audit_logs.services import record_audit
from features.models import FeatureSnapshot
from models.models import ModelVersion
from models.training import predict_with_factors

from .models import (
    PredictionRecord,
    PredictionRun,
    ThresholdVersion,
)


class PredictionError(Exception):
    code = "PREDICTION_FAILED"


class PredictionSourceInvalid(PredictionError):
    code = "INVALID_PREDICTION_SOURCE"


class PredictionAccessDenied(PredictionError):
    code = "PREDICTION_ACCESS_DENIED"


@dataclass(frozen=True)
class PredictionResult:
    run: PredictionRun
    created: bool


def risk_level_for_probability(probability, threshold_version):
    value = Decimal(str(probability))
    if value >= threshold_version.red_threshold:
        return PredictionRecord.RiskLevel.RED
    if value >= threshold_version.yellow_threshold:
        return PredictionRecord.RiskLevel.YELLOW
    if value >= threshold_version.blue_threshold:
        return PredictionRecord.RiskLevel.BLUE
    return PredictionRecord.RiskLevel.NONE


def run_batch_prediction(
    *,
    snapshot_id,
    model_version_id,
    threshold_version_id,
    actor,
    request_key,
):
    if not request_key:
        raise PredictionSourceInvalid("预测请求键不能为空")
    existing = PredictionRun.objects.filter(request_key=request_key).first()
    if existing is not None:
        if not PredictionRun.objects.visible_to(actor).filter(
            pk=existing.pk
        ).exists():
            raise PredictionAccessDenied("无权访问该预测批次")
        record_audit(
            actor=actor,
            action=AuditEvent.Action.PREDICTION,
            result=AuditEvent.Result.DUPLICATE,
            object_type="PredictionRun",
            object_id=existing.pk,
            details={"request_key": request_key},
        )
        return PredictionResult(existing, created=False)

    snapshot = FeatureSnapshot.objects.select_related(
        "course_offering"
    ).filter(
        pk=snapshot_id,
        status=FeatureSnapshot.Status.READY,
    ).first()
    if snapshot is None:
        raise PredictionSourceInvalid("特征快照不存在或尚未就绪")
    if not CourseOffering.objects.visible_to(actor).filter(
        pk=snapshot.course_offering_id
    ).exists():
        raise PredictionAccessDenied("无权预测该课程班")

    model = ModelVersion.objects.filter(pk=model_version_id).first()
    if model is None or model.state != ModelVersion.State.ACTIVE:
        raise PredictionSourceInvalid("必须使用已启用模型")
    threshold = ThresholdVersion.objects.filter(
        pk=threshold_version_id,
        state=ThresholdVersion.State.ACTIVE,
    ).first()
    if threshold is None:
        raise PredictionSourceInvalid("必须使用已启用阈值版本")

    if not snapshot.records.exists():
        raise PredictionSourceInvalid("特征快照没有可预测记录")

    try:
        run = PredictionRun.objects.create(
            snapshot=snapshot,
            model_version=model,
            threshold_version=threshold,
            request_key=request_key,
            status=PredictionRun.Status.QUEUED,
            created_by=actor,
        )
    except IntegrityError:
        existing = PredictionRun.objects.get(request_key=request_key)
        return PredictionResult(existing, created=False)

    run.status = PredictionRun.Status.RUNNING
    run.started_at = timezone.now()
    run.save(update_fields=["status", "started_at"])

    try:
        feature_records = list(
            snapshot.records.select_related("enrollment").order_by("pk")
        )
        sufficient = [
            record for record in feature_records if not record.is_insufficient
        ]
        probabilities, factors = (
            predict_with_factors(
                model,
                [record.features for record in sufficient],
            )
            if sufficient
            else ([], [])
        )
        probability_by_id = {
            record.pk: probability
            for record, probability in zip(sufficient, probabilities)
        }
        factors_by_id = {
            record.pk: factor
            for record, factor in zip(sufficient, factors)
        }

        predictions = []
        for record in feature_records:
            if record.is_insufficient:
                probability = None
                risk_level = PredictionRecord.RiskLevel.INSUFFICIENT
                top_factors = []
            else:
                probability = probability_by_id[record.pk]
                risk_level = risk_level_for_probability(probability, threshold)
                top_factors = factors_by_id[record.pk]
            predictions.append(
                PredictionRecord(
                    run=run,
                    feature_record=record,
                    enrollment=record.enrollment,
                    model_version=model,
                    threshold_version=threshold,
                    probability=(
                        Decimal(str(probability)) if probability is not None else None
                    ),
                    risk_level=risk_level,
                    top_factors=top_factors,
                )
            )

        with transaction.atomic():
            PredictionRecord.objects.bulk_create(predictions, batch_size=1000)
            run.status = PredictionRun.Status.SUCCEEDED
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "finished_at"])
            record_audit(
                actor=actor,
                action=AuditEvent.Action.PREDICTION,
                object_type="PredictionRun",
                object_id=run.pk,
                details={
                    "request_key": request_key,
                    "snapshot_id": snapshot.pk,
                    "model_version_id": model.pk,
                    "threshold_version_id": threshold.pk,
                    "record_count": len(predictions),
                },
            )
        return PredictionResult(run, created=True)
    except Exception as exc:
        run.status = PredictionRun.Status.FAILED
        run.finished_at = timezone.now()
        run.error_summary = {
            "code": getattr(exc, "code", PredictionError.code),
            "message": str(exc),
        }
        run.save(
            update_fields=["status", "finished_at", "error_summary"]
        )
        record_audit(
            actor=actor,
            action=AuditEvent.Action.PREDICTION,
            result=AuditEvent.Result.FAILED,
            object_type="PredictionRun",
            object_id=run.pk,
            details={
                "request_key": request_key,
                "error_summary": run.error_summary,
            },
        )
        if isinstance(exc, PredictionError):
            raise
        raise PredictionError("批量预测失败") from exc
