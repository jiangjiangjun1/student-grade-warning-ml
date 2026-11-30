from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from django.db import IntegrityError, transaction
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from audit_logs.models import AuditEvent
from audit_logs.services import record_audit
from data_imports.models import DatasetBatch, FollowUpResult
from interventions.models import InterventionCase, InterventionUpdate
from warning_center.models import PredictionRun

from .models import EvaluationResult


class FollowupError(Exception):
    pass


class FollowupAccessDenied(FollowupError):
    pass


class FollowupSourceInvalid(FollowupError):
    pass


@dataclass(frozen=True)
class EvaluationOutcome:
    evaluation: EvaluationResult
    created: bool


def evaluate_predictions(prediction_run_id, followup_batch_id, actor):
    existing = EvaluationResult.objects.filter(
        prediction_run_id=prediction_run_id,
        followup_batch_id=followup_batch_id,
    ).first()
    if existing is not None:
        if not EvaluationResult.objects.visible_to(actor).filter(
            pk=existing.pk
        ).exists():
            raise FollowupAccessDenied("无权访问该回验结果")
        record_audit(
            actor=actor,
            action=AuditEvent.Action.FOLLOWUP,
            result=AuditEvent.Result.DUPLICATE,
            object_type="EvaluationResult",
            object_id=existing.pk,
            details={
                "prediction_run_id": prediction_run_id,
                "followup_batch_id": followup_batch_id,
            },
        )
        return EvaluationOutcome(existing, created=False)

    run = PredictionRun.objects.visible_to(actor).filter(
        pk=prediction_run_id,
        status=PredictionRun.Status.SUCCEEDED,
    ).select_related("threshold_version").first()
    if run is None:
        raise FollowupAccessDenied("无权访问该成功预测批次")
    followup_batch = DatasetBatch.objects.visible_to(actor).filter(
        pk=followup_batch_id,
        import_type=DatasetBatch.ImportType.FOLLOW_UP,
        status=DatasetBatch.Status.VALIDATED,
    ).first()
    if followup_batch is None:
        raise FollowupSourceInvalid("回验批次不存在、类型错误或尚未通过校验")

    predictions = list(
        run.records.exclude(probability=None)
        .exclude(risk_level="INSUFFICIENT")
        .select_related("enrollment")
    )
    followups = {
        result.enrollment_id: float(result.final_total_score)
        for result in FollowUpResult.objects.filter(batch=followup_batch)
    }
    matched = [
        (record, followups[record.enrollment_id])
        for record in predictions
        if record.enrollment_id in followups
    ]
    if not matched:
        raise FollowupSourceInvalid("预测记录与回验批次没有可匹配记录")

    y_true = np.array([score < 60 for _, score in matched], dtype=int)
    alert_threshold = run.threshold_version.yellow_threshold
    y_alert = np.array(
        [record.probability >= alert_threshold for record, _ in matched],
        dtype=int,
    )
    probabilities = np.array(
        [float(record.probability) for record, _ in matched],
        dtype=float,
    )
    metrics = _metrics(y_true, y_alert, probabilities)
    prediction_enrollment_ids = {record.enrollment_id for record in predictions}
    matched_ids = {
        enrollment_id
        for enrollment_id in followups
        if enrollment_id in prediction_enrollment_ids
    }
    cases = list(
        InterventionCase.objects.filter(
            prediction__in=[record for record, _ in matched]
        )
    )
    status_counts = Counter(case.status for case in cases)
    intervention_summary = {
        "total_cases": len(cases),
        "status_counts": dict(status_counts),
        "observed_outcomes": _observed_intervention_outcomes(
            cases,
            followups,
        ),
    }

    try:
        with transaction.atomic():
            evaluation = EvaluationResult.objects.create(
                prediction_run=run,
                followup_batch=followup_batch,
                metrics=metrics,
                intervention_summary=intervention_summary,
                matched_count=len(matched),
                excluded_insufficient_count=run.records.filter(
                    risk_level="INSUFFICIENT"
                ).count(),
                unmatched_prediction_count=len(predictions) - len(matched),
                unmatched_followup_count=len(
                    set(followups) - matched_ids
                ),
                created_by=actor,
            )
            for case in cases:
                if case.status == InterventionCase.Status.COMPLETED:
                    previous_status = case.status
                    case.status = InterventionCase.Status.FOLLOWED_UP
                    case.save(update_fields=["status", "updated_at"])
                    InterventionUpdate.objects.create(
                        case=case,
                        actor=actor,
                        action=InterventionUpdate.Action.STATUS_CHANGE,
                        from_status=previous_status,
                        to_status=InterventionCase.Status.FOLLOWED_UP,
                        measure_summary="期末回验结果已匹配",
                    )
            record_audit(
                actor=actor,
                action=AuditEvent.Action.FOLLOWUP,
                object_type="EvaluationResult",
                object_id=evaluation.pk,
                details={
                    "prediction_run_id": run.pk,
                    "followup_batch_id": followup_batch.pk,
                    "matched_count": len(matched),
                    "metrics": metrics,
                },
            )
        return EvaluationOutcome(evaluation, created=True)
    except IntegrityError:
        return EvaluationOutcome(
            EvaluationResult.objects.get(
                prediction_run=run,
                followup_batch=followup_batch,
            ),
            created=False,
        )


def _metrics(y_true, y_alert, probabilities):
    matrix = confusion_matrix(y_true, y_alert, labels=[0, 1])
    tn, fp, fn, tp = matrix.ravel()
    auc = (
        float(roc_auc_score(y_true, probabilities))
        if len(set(y_true)) == 2
        else None
    )
    return {
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
        "accuracy": float(accuracy_score(y_true, y_alert)),
        "recall": float(recall_score(y_true, y_alert, zero_division=0)),
        "false_positive_rate": float(fp / (fp + tn)) if fp + tn else 0.0,
        "precision": float(
            precision_score(y_true, y_alert, zero_division=0)
        ),
        "f1": float(f1_score(y_true, y_alert, zero_division=0)),
        "auc": auc,
        "brier_score": float(np.mean((probabilities - y_true) ** 2)),
    }


def _observed_intervention_outcomes(cases, followups):
    result = {"pass": 0, "fail": 0}
    for case in cases:
        score = followups.get(case.prediction.enrollment_id)
        if score is None:
            continue
        result["fail" if score < 60 else "pass"] += 1
    return result
