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
    return {
        "warning_count": warnings.count(),
        "risk_distribution": _count_values(warnings, "risk_level"),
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
            "warning_id",
            "student_no",
            "term_code",
            "course_code",
            "class_code",
            "probability",
            "risk_level",
            "completeness",
        ]
    )
    records = PredictionRecord.objects.visible_to(user).select_related(
        "enrollment__student",
        "feature_record",
        "run__snapshot__course_offering__term",
        "run__snapshot__course_offering__course",
    )
    for record in records:
        offering = record.run.snapshot.course_offering
        writer.writerow(
            [
                record.pk,
                record.enrollment.student.student_no,
                offering.term.code,
                offering.course.code,
                offering.class_code,
                record.probability if record.probability is not None else "",
                record.risk_level,
                record.feature_record.completeness,
            ]
        )
    return output.getvalue()


def _count_values(queryset, field):
    return dict(Counter(queryset.values_list(field, flat=True)))
