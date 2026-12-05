import csv
import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import CourseOffering, Enrollment
from audit_logs.models import AuditEvent
from audit_logs.services import record_audit

from .models import (
    DatasetBatch,
    DatasetError,
    FollowUpResult,
    HistoricalOutcome,
    ProcessRecord,
)
from .labels import (
    HEADER_ALIASES,
    OUTCOME_HEADER_LABELS,
    OUTCOME_HEADERS,
    OUTCOME_TEMPLATE_HEADERS,
    PROCESS_HEADER_LABELS,
    PROCESS_HEADERS,
    PROCESS_TEMPLATE_HEADERS,
)


MAX_FILE_SIZE = 10 * 1024 * 1024

FORBIDDEN_FIELDS = {
    "final_total_score",
    "exam_score",
    "makeup_score",
    "name",
    "gender",
    "ethnicity",
    "family_income",
}

RATE_FIELDS = (
    "assignment_completion_rate",
    "quiz_completion_rate",
    "attendance_rate",
    "midterm_rank_percentile",
)

SCORE_FIELDS = (
    "assignment_average_score",
    "quiz_average_score",
    "midterm_score",
    "prior_course_average",
)

COUNT_FIELDS = (
    "late_submission_count",
    "missing_submission_count",
    "absence_count",
    "discussion_posts",
    "prior_failed_courses",
)


@dataclass(frozen=True)
class ImportResult:
    batch: DatasetBatch
    created: bool


def import_dataset(uploaded_file, import_type, user):
    if import_type not in DatasetBatch.ImportType.values:
        raise ValueError(f"Unsupported import type: {import_type}")

    raw = uploaded_file.read()
    file_hash = hashlib.sha256(raw).hexdigest()
    existing = DatasetBatch.objects.filter(
        import_type=import_type,
        file_sha256=file_hash,
    ).first()
    if existing is not None:
        result = ImportResult(existing, created=False)
        _audit_import(user, result, AuditEvent.Result.DUPLICATE)
        return result

    filename = Path(uploaded_file.name).name
    batch = DatasetBatch(
        import_type=import_type,
        uploaded_by=user,
        source_file=ContentFile(raw, name=filename),
        original_filename=filename,
        file_sha256=file_hash,
        file_size=len(raw),
        status=DatasetBatch.Status.VALIDATING,
    )
    try:
        batch.save()
    except IntegrityError:
        result = ImportResult(
            DatasetBatch.objects.get(
                import_type=import_type,
                file_sha256=file_hash,
            ),
            created=False,
        )
        _audit_import(user, result, AuditEvent.Result.DUPLICATE)
        return result

    errors = []
    if not filename.lower().endswith(".csv"):
        _add_error(errors, batch, 1, "", "INVALID_FILE_TYPE", "文件必须是 CSV")
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )

    if len(raw) > MAX_FILE_SIZE:
        _add_error(errors, batch, 1, "", "FILE_TOO_LARGE", "文件不能超过 10 MB")
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _add_error(errors, batch, 1, "", "INVALID_ENCODING", "文件必须使用 UTF-8 编码")
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )

    expected_headers = (
        PROCESS_HEADERS
        if import_type == DatasetBatch.ImportType.PROCESS
        else OUTCOME_HEADERS
    )
    reader = csv.DictReader(io.StringIO(text, newline=""))
    headers = _normalize_headers(reader.fieldnames or ())
    if len(set(headers)) != len(headers):
        _add_error(
            errors,
            batch,
            1,
            "",
            "DUPLICATE_HEADERS",
            "CSV 表头存在重复字段",
        )
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )
    reader.fieldnames = list(headers)

    forbidden = sorted(set(headers) & FORBIDDEN_FIELDS)
    if forbidden and import_type == DatasetBatch.ImportType.PROCESS:
        for field in forbidden:
            _add_error(
                errors,
                batch,
                1,
                field,
                "FORBIDDEN_FEATURE_FIELD",
                "过程数据不得包含期末成绩或敏感字段",
            )
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )

    named_headers = (
        expected_headers[0],
        "student_name",
        *expected_headers[1:],
    )
    if headers not in {expected_headers, named_headers}:
        _add_error(
            errors,
            batch,
            1,
            "",
            "INVALID_HEADERS",
            "CSV 表头与固定模板不一致",
        )
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=0,
            valid_rows=0,
        )

    parsed_records = []
    seen_keys = set()
    total_rows = 0
    valid_rows = 0
    for row_number, row in enumerate(reader, start=2):
        if not any(value not in (None, "") for value in row.values()):
            continue
        total_rows += 1
        row_errors = []
        if None in row:
            _add_error(
                row_errors or errors,
                batch,
                row_number,
                "",
                "INVALID_COLUMN_COUNT",
                "该行字段数量与表头不一致",
            )
            continue

        enrollment, offering = _resolve_enrollment(
            row,
            user,
            errors,
            batch,
            row_number,
        )
        if enrollment is None:
            continue

        key = (row["student_no"].strip(), str(offering.pk))
        if key in seen_keys:
            _add_error(
                errors,
                batch,
                row_number,
                "student_no",
                "DUPLICATE_STUDENT_OFFERING",
                "同一学生课程班在文件中重复",
            )
            continue
        seen_keys.add(key)

        if import_type == DatasetBatch.ImportType.PROCESS:
            record = _parse_process_record(
                row,
                offering,
                enrollment,
                errors,
                batch,
                row_number,
            )
        else:
            record = _parse_outcome_record(
                row,
                offering,
                enrollment,
                errors,
                batch,
                row_number,
                import_type,
            )

        if record is not None:
            parsed_records.append(record)
            valid_rows += 1

    if errors:
        return _finish_failed_with_audit(
            batch,
            user,
            errors,
            total_rows=total_rows,
            valid_rows=valid_rows,
        )

    with transaction.atomic():
        if import_type == DatasetBatch.ImportType.PROCESS:
            ProcessRecord.objects.bulk_create(parsed_records)
        elif import_type == DatasetBatch.ImportType.HISTORICAL_OUTCOME:
            HistoricalOutcome.objects.bulk_create(parsed_records)
        else:
            FollowUpResult.objects.bulk_create(parsed_records)
        batch.status = DatasetBatch.Status.VALIDATED
        batch.total_rows = total_rows
        batch.valid_rows = valid_rows
        batch.invalid_rows = 0
        batch.save(update_fields=["status", "total_rows", "valid_rows", "invalid_rows", "updated_at"])
        result = ImportResult(batch, created=True)
        _audit_import(user, result, AuditEvent.Result.SUCCESS)
        return result


def import_template_csv(import_type):
    if import_type == DatasetBatch.ImportType.PROCESS:
        headers = PROCESS_TEMPLATE_HEADERS
    elif import_type in {
        DatasetBatch.ImportType.HISTORICAL_OUTCOME,
        DatasetBatch.ImportType.FOLLOW_UP,
    }:
        headers = OUTCOME_TEMPLATE_HEADERS
    else:
        raise ValueError(f"Unsupported import type: {import_type}")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    return "\ufeff" + output.getvalue()


def _normalize_headers(headers):
    return tuple(
        HEADER_ALIASES.get(str(header).strip(), str(header).strip())
        for header in headers
    )


def _resolve_enrollment(row, user, errors, batch, row_number):
    student_no = (row.get("student_no") or "").strip()
    if not student_no:
        _add_error(
            errors,
            batch,
            row_number,
            "student_no",
            "INVALID_STUDENT_NO",
            "学生编号不能为空",
        )
        return None, None

    try:
        offering_id = int(row.get("course_offering_id", ""))
    except (TypeError, ValueError):
        _add_error(
            errors,
            batch,
            row_number,
            "course_offering_id",
            "UNKNOWN_COURSE_OFFERING",
            "课程班不存在",
        )
        return None, None

    offering = CourseOffering.objects.filter(pk=offering_id).first()
    if offering is None:
        _add_error(
            errors,
            batch,
            row_number,
            "course_offering_id",
            "UNKNOWN_COURSE_OFFERING",
            "课程班不存在",
        )
        return None, None

    if not CourseOffering.objects.visible_to(user).filter(pk=offering_id).exists():
        _add_error(
            errors,
            batch,
            row_number,
            "course_offering_id",
            "FORBIDDEN_OFFERING",
            "无权导入该课程班",
        )
        return None, None

    enrollment = (
        Enrollment.objects.select_related("student")
        .filter(student__student_no=student_no, course_offering=offering)
        .first()
    )
    if enrollment is None:
        _add_error(
            errors,
            batch,
            row_number,
            "student_no",
            "UNKNOWN_ENROLLMENT",
            "学生不在该课程班",
        )
        return None, None
    if "student_name" in row:
        student_name = (row.get("student_name") or "").strip()
        if not student_name:
            _add_error(
                errors,
                batch,
                row_number,
                "student_name",
                "STUDENT_NAME_REQUIRED",
                "姓名不能为空",
            )
        elif student_name != enrollment.student.display_name:
            _add_error(
                errors,
                batch,
                row_number,
                "student_name",
                "STUDENT_NAME_MISMATCH",
                "姓名与学号对应学生不一致",
            )
    return enrollment, offering


def _parse_process_record(
    row,
    offering,
    enrollment,
    errors,
    batch,
    row_number,
):
    values = {}
    observed_week = _parse_int(
        row["observed_through_week"],
        "observed_through_week",
        errors,
        batch,
        row_number,
        minimum=1,
        maximum=offering.cutoff_week,
        code="INVALID_OBSERVATION_WEEK",
    )
    updated_at = _parse_datetime(
        row["data_updated_at"],
        "data_updated_at",
        errors,
        batch,
        row_number,
    )
    if updated_at is not None and updated_at > offering.cutoff_at:
        _add_error(
            errors,
            batch,
            row_number,
            "data_updated_at",
            "FEATURE_AFTER_CUTOFF",
            "数据更新时间晚于预测时点",
        )

    for field in RATE_FIELDS:
        values[field] = _parse_decimal(
            row[field],
            field,
            errors,
            batch,
            row_number,
            minimum=Decimal("0"),
            maximum=Decimal("1"),
            code="INVALID_RATE_RANGE",
        )
    for field in SCORE_FIELDS:
        values[field] = _parse_decimal(
            row[field],
            field,
            errors,
            batch,
            row_number,
            minimum=Decimal("0"),
            maximum=Decimal("100"),
            code="INVALID_SCORE_RANGE",
        )
    values["quiz_recent_delta"] = _parse_decimal(
        row["quiz_recent_delta"],
        "quiz_recent_delta",
        errors,
        batch,
        row_number,
        minimum=Decimal("-100"),
        maximum=Decimal("100"),
        code="INVALID_SCORE_DELTA",
    )
    values["platform_study_minutes"] = _parse_decimal(
        row["platform_study_minutes"],
        "platform_study_minutes",
        errors,
        batch,
        row_number,
        minimum=Decimal("0"),
        code="INVALID_STUDY_MINUTES",
    )
    for field in COUNT_FIELDS:
        values[field] = _parse_int(
            row[field],
            field,
            errors,
            batch,
            row_number,
            minimum=0,
            maximum=None,
            code="INVALID_NON_NEGATIVE_COUNT",
        )
    values["platform_active_days"] = _parse_int(
        row["platform_active_days"],
        "platform_active_days",
        errors,
        batch,
        row_number,
        minimum=0,
        maximum=offering.cutoff_week * 7,
        code="INVALID_ACTIVE_DAYS",
    )

    if any(error.batch is batch and error.row_number == row_number for error in errors):
        return None
    if observed_week is None or updated_at is None:
        return None
    return ProcessRecord(
        batch=batch,
        enrollment=enrollment,
        observed_through_week=observed_week,
        data_updated_at=updated_at,
        **values,
    )


def _parse_outcome_record(
    row,
    offering,
    enrollment,
    errors,
    batch,
    row_number,
    import_type,
):
    score = _parse_decimal(
        row["final_total_score"],
        "final_total_score",
        errors,
        batch,
        row_number,
        minimum=Decimal("0"),
        maximum=Decimal("100"),
        code="INVALID_SCORE_RANGE",
    )
    published_at = _parse_datetime(
        row["published_at"],
        "published_at",
        errors,
        batch,
        row_number,
    )
    if published_at is not None and published_at < offering.end_at:
        _add_error(
            errors,
            batch,
            row_number,
            "published_at",
            "OUTCOME_BEFORE_COURSE_END",
            "结果公布时间不得早于课程结束时间",
        )
    if any(error.batch is batch and error.row_number == row_number for error in errors):
        return None
    model = (
        HistoricalOutcome
        if import_type == DatasetBatch.ImportType.HISTORICAL_OUTCOME
        else FollowUpResult
    )
    return model(
        batch=batch,
        enrollment=enrollment,
        final_total_score=score,
        published_at=published_at,
    )


def _parse_decimal(
    raw,
    field,
    errors,
    batch,
    row_number,
    minimum,
    maximum=None,
    code="INVALID_NUMBER",
):
    if raw in (None, ""):
        return None
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation:
        _add_error(errors, batch, row_number, field, code, "字段必须是有效数字")
        return None
    if value < minimum or (maximum is not None and value > maximum):
        _add_error(errors, batch, row_number, field, code, "字段超出允许范围")
        return None
    return value


def _parse_int(
    raw,
    field,
    errors,
    batch,
    row_number,
    minimum,
    maximum=None,
    code="INVALID_INTEGER",
):
    if raw in (None, ""):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        _add_error(errors, batch, row_number, field, code, "字段必须是整数")
        return None
    if value < minimum or (maximum is not None and value > maximum):
        _add_error(errors, batch, row_number, field, code, "字段超出允许范围")
        return None
    return value


def _parse_datetime(raw, field, errors, batch, row_number):
    try:
        value = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        _add_error(
            errors,
            batch,
            row_number,
            field,
            "INVALID_DATETIME",
            "字段必须是 ISO 8601 时间",
        )
        return None
    if timezone.is_naive(value):
        value = timezone.make_aware(value)
    return value


def _add_error(errors, batch, row_number, field_name, error_code, message):
    errors.append(
        DatasetError(
            batch=batch,
            row_number=row_number,
            field_name=field_name,
            error_code=error_code,
            message=message,
        )
    )


def _finish_failed(batch, errors, total_rows, valid_rows):
    summary = Counter(error.error_code for error in errors)
    batch.status = DatasetBatch.Status.VALIDATION_FAILED
    batch.total_rows = total_rows
    batch.valid_rows = valid_rows
    batch.invalid_rows = total_rows - valid_rows if total_rows else 1
    batch.error_summary = {
        "total": len(errors),
        "by_code": dict(summary),
    }
    batch.save(
        update_fields=[
            "status",
            "total_rows",
            "valid_rows",
            "invalid_rows",
            "error_summary",
            "updated_at",
        ]
    )
    DatasetError.objects.bulk_create(errors)
    return ImportResult(batch, created=True)


def _finish_failed_with_audit(
    batch,
    actor,
    errors,
    *,
    total_rows,
    valid_rows,
):
    with transaction.atomic():
        result = _finish_failed(
            batch,
            errors,
            total_rows=total_rows,
            valid_rows=valid_rows,
        )
        _audit_import(actor, result, AuditEvent.Result.FAILED)
        return result


def _audit_import(actor, result, audit_result):
    batch = result.batch
    record_audit(
        actor=actor,
        action=AuditEvent.Action.IMPORT,
        result=audit_result,
        object_type="DatasetBatch",
        object_id=batch.pk,
        details={
            "import_type": batch.import_type,
            "filename": batch.original_filename,
            "status": batch.status,
            "total_rows": batch.total_rows,
            "valid_rows": batch.valid_rows,
            "invalid_rows": batch.invalid_rows,
            "error_summary": batch.error_summary,
        },
    )
