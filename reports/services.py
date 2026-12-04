import csv
import io
from collections import Counter

from followups.models import EvaluationResult
from interventions.models import InterventionCase
from warning_center.models import PredictionRecord


def build_report_context(user):
    warnings = PredictionRecord.objects.visible_to(user)
    evaluations = EvaluationResult.objects.visible_to(user)
    cases = InterventionCase.objects.visible_to(user)
    warning_records = warnings.exclude(risk_level="NONE")
    risk_distribution = _count_values(warning_records, "risk_level")
    warning_count = sum(risk_distribution.values())
    risk_percentages = {
        level: (
            risk_distribution.get(level, 0) / warning_count * 100
            if warning_count
            else 0
        )
        for level in ("RED", "YELLOW", "BLUE", "INSUFFICIENT")
    }
    return {
        "warning_count": warning_count,
        "risk_distribution": risk_distribution,
        "risk_percentages": risk_percentages,
        "evaluation_count": evaluations.count(),
        "latest_evaluations": evaluations.select_related(
            "prediction_run__snapshot__course_offering",
            "followup_batch",
        )[:10],
        "intervention_status_counts": _count_values(cases, "status"),
    }


def warning_report_csv(user):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "预警编号",
            "学号",
            "学期",
            "课程代码",
            "课程名称",
            "课程班",
            "预测概率（0-1）",
            "风险等级",
            "数据完整度（0-1）",
        ]
    )
    records = PredictionRecord.objects.visible_to(user).select_related(
        "enrollment__student",
        "feature_record",
        "run__snapshot__course_offering__term",
        "run__snapshot__course_offering__course",
    ).exclude(risk_level="NONE")
    for record in records:
        offering = record.run.snapshot.course_offering
        writer.writerow(
            [
                record.pk,
                _csv_safe(record.enrollment.student.student_no),
                _csv_safe(_term_label(offering.term.code)),
                _csv_safe(offering.course.code),
                _csv_safe(offering.course.name),
                _csv_safe(offering.class_code),
                record.probability if record.probability is not None else "",
                record.get_risk_level_display(),
                record.feature_record.completeness,
            ]
        )
    return "\ufeff" + output.getvalue()


def _count_values(queryset, field):
    return dict(Counter(queryset.values_list(field, flat=True)))


def _csv_safe(value):
    text = str(value)
    if text.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def _term_label(code):
    return {
        "2025-AUTUMN": "2025-2026学年第一学期",
        "2026-SPRING": "2025-2026学年第二学期",
        "2026-AUTUMN": "2026-2027学年第一学期",
    }.get(code, code)
