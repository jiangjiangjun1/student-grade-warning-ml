from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction

from academics.models import CourseOffering
from data_imports.models import DatasetBatch, ProcessRecord

from .models import FeatureRecord, FeatureSnapshot


FEATURE_SCHEMA_VERSION = "v1"
COMPLETENESS_THRESHOLD = Decimal("0.80")

FEATURE_FIELDS = (
    "assignment_completion_rate",
    "assignment_average_score",
    "late_submission_count",
    "missing_submission_count",
    "quiz_completion_rate",
    "quiz_average_score",
    "quiz_recent_delta",
    "attendance_rate",
    "absence_count",
    "midterm_score",
    "midterm_rank_percentile",
    "platform_active_days",
    "platform_study_minutes",
    "discussion_posts",
    "prior_course_average",
    "prior_failed_courses",
)


class SnapshotBuildError(Exception):
    code = "SNAPSHOT_BUILD_FAILED"


class SnapshotSourceInvalid(SnapshotBuildError):
    code = "INVALID_SNAPSHOT_SOURCE"


class SnapshotAccessDenied(SnapshotBuildError):
    code = "SNAPSHOT_ACCESS_DENIED"


@dataclass(frozen=True)
class SnapshotResult:
    snapshot: FeatureSnapshot
    created: bool


def build_feature_snapshot(batch_id, offering_id, actor):
    batch = DatasetBatch.objects.filter(
        pk=batch_id,
        import_type=DatasetBatch.ImportType.PROCESS,
    ).first()
    if batch is None:
        raise SnapshotSourceInvalid("过程数据批次不存在")

    offering = CourseOffering.objects.filter(pk=offering_id).first()
    if offering is None:
        raise SnapshotSourceInvalid("课程班不存在")
    if not CourseOffering.objects.visible_to(actor).filter(pk=offering.pk).exists():
        raise SnapshotAccessDenied("无权构建该课程班快照")

    snapshot = FeatureSnapshot.objects.filter(
        batch=batch,
        course_offering=offering,
        cutoff_at=offering.cutoff_at,
        schema_version=FEATURE_SCHEMA_VERSION,
    ).first()
    if snapshot is not None and snapshot.status == FeatureSnapshot.Status.READY:
        return SnapshotResult(snapshot, created=False)

    allowed_batch_statuses = {
        DatasetBatch.Status.VALIDATED,
        DatasetBatch.Status.FEATURE_READY,
        DatasetBatch.Status.FEATURE_FAILED,
    }
    if batch.status not in allowed_batch_statuses:
        raise SnapshotSourceInvalid("只有校验通过的过程数据批次可构建快照")

    if snapshot is None:
        snapshot = FeatureSnapshot.objects.create(
            batch=batch,
            course_offering=offering,
            cutoff_at=offering.cutoff_at,
            schema_version=FEATURE_SCHEMA_VERSION,
            feature_names=list(FEATURE_FIELDS),
            status=FeatureSnapshot.Status.BUILDING,
            created_by=actor,
        )
    else:
        snapshot.status = FeatureSnapshot.Status.BUILDING
        snapshot.error_summary = {}
        snapshot.save(update_fields=["status", "error_summary", "updated_at"])

    batch.status = DatasetBatch.Status.FEATURE_BUILDING
    batch.save(update_fields=["status", "updated_at"])

    try:
        process_records = ProcessRecord.objects.filter(
            batch=batch,
            enrollment__course_offering=offering,
            observed_through_week__lte=offering.cutoff_week,
            data_updated_at__lte=offering.cutoff_at,
        ).select_related("enrollment")
        feature_records = [
            _make_feature_record(snapshot, process_record)
            for process_record in process_records
        ]
        if not feature_records:
            raise SnapshotBuildError("批次中没有可用于该课程班的截止时点数据")

        with transaction.atomic():
            FeatureRecord.objects.bulk_create(feature_records)
            snapshot.status = FeatureSnapshot.Status.READY
            snapshot.record_count = len(feature_records)
            snapshot.save(
                update_fields=["status", "record_count", "updated_at"]
            )
            batch.status = DatasetBatch.Status.FEATURE_READY
            batch.save(update_fields=["status", "updated_at"])
        return SnapshotResult(snapshot, created=True)
    except Exception as exc:
        snapshot.status = FeatureSnapshot.Status.FAILED
        snapshot.error_summary = {
            "code": getattr(exc, "code", SnapshotBuildError.code),
            "message": str(exc),
        }
        snapshot.save(update_fields=["status", "error_summary", "updated_at"])
        batch.status = DatasetBatch.Status.FEATURE_FAILED
        batch.save(update_fields=["status", "updated_at"])
        if isinstance(exc, SnapshotBuildError):
            raise
        raise SnapshotBuildError("特征快照构建失败") from exc


def _make_feature_record(snapshot, process_record):
    features = {
        field: _json_value(getattr(process_record, field))
        for field in FEATURE_FIELDS
    }
    present = sum(value is not None for value in features.values())
    completeness = (Decimal(present) / Decimal(len(FEATURE_FIELDS))).quantize(
        Decimal("0.0001")
    )
    return FeatureRecord(
        snapshot=snapshot,
        enrollment=process_record.enrollment,
        features=features,
        completeness=completeness,
        is_insufficient=completeness < COMPLETENESS_THRESHOLD,
    )


def _json_value(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value
