from collections import Counter

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render

from academics.models import CourseOffering, Term
from interventions.models import InterventionCase

from .models import PredictionRecord, PredictionRun


@login_required
def warning_list(request):
    all_visible = PredictionRecord.objects.visible_to(request.user)
    risk_counts = Counter(
        all_visible.exclude(risk_level="NONE").values_list(
            "risk_level",
            flat=True,
        )
    )
    base_warnings = (
        all_visible
        if request.GET.get("risk") == "NONE"
        else all_visible.exclude(risk_level="NONE")
    )
    warnings = base_warnings.select_related(
        "enrollment__student",
        "run__snapshot__course_offering__course",
        "run__snapshot__course_offering__term",
        "feature_record",
        "intervention",
    )
    risk_level = request.GET.get("risk")
    if risk_level in PredictionRecord.RiskLevel.values:
        warnings = warnings.filter(risk_level=risk_level)
    offering_id = request.GET.get("offering")
    if offering_id:
        warnings = warnings.filter(
            run__snapshot__course_offering_id=offering_id
        )
    term_id = request.GET.get("term")
    if term_id:
        warnings = warnings.filter(
            run__snapshot__course_offering__term_id=term_id
        )
    handling_status = request.GET.get("status")
    if handling_status == "UNHANDLED":
        warnings = warnings.filter(intervention__isnull=True)
    elif handling_status in {
        "PENDING",
        "IN_PROGRESS",
        "COMPLETED",
        "FOLLOWED_UP",
        "CANCELLED",
    }:
        warnings = warnings.filter(intervention__status=handling_status)
    search_query = request.GET.get("q", "").strip()
    if search_query:
        warnings = warnings.filter(
            Q(enrollment__student__student_no__icontains=search_query)
            | Q(enrollment__student__display_name__icontains=search_query)
            | Q(
                run__snapshot__course_offering__course__code__icontains=search_query
            )
            | Q(
                run__snapshot__course_offering__course__name__icontains=search_query
            )
        )
    warnings = warnings.order_by("-probability", "pk")
    paginator = Paginator(warnings, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    query_params = request.GET.copy()
    query_params.pop("page", None)
    visible_offerings = CourseOffering.objects.visible_to(request.user)
    return render(
        request,
        "warnings/warning_list.html",
        {
            "warnings": page_obj,
            "page_obj": page_obj,
            "filter_query": query_params.urlencode(),
            "risk_counts": risk_counts,
            "warning_total": sum(risk_counts.values()),
            "terms": Term.objects.filter(
                offerings__in=visible_offerings
            ).distinct(),
            "offerings": visible_offerings,
        },
    )


@login_required
def warning_detail(request, pk):
    warning = get_object_or_404(
        PredictionRecord.objects.visible_to(request.user).select_related(
            "enrollment__student",
            "run__snapshot__course_offering__course",
            "run__snapshot__course_offering__term",
            "model_version",
            "threshold_version",
        ),
        pk=pk,
    )
    intervention = (
        InterventionCase.objects.visible_to(request.user)
        .filter(prediction=warning)
        .select_related("owner")
        .first()
    )
    intervention_updates = (
        intervention.updates.select_related("actor")
        if intervention
        else []
    )
    top_factors = [dict(factor) for factor in warning.top_factors]
    max_contribution = max(
        (abs(float(factor.get("contribution", 0))) for factor in top_factors),
        default=1,
    ) or 1
    for factor in top_factors:
        factor["bar_width"] = (
            abs(float(factor.get("contribution", 0))) / max_contribution * 100
        )
    feature_summary = [
        {
            "feature": factor.get("feature", ""),
            "value": warning.feature_record.features.get(
                factor.get("feature", ""),
                "—",
            ),
        }
        for factor in top_factors
    ]
    return render(
        request,
        "warnings/warning_detail.html",
        {
            "warning": warning,
            "top_factors": top_factors,
            "feature_summary": feature_summary,
            "intervention": intervention,
            "intervention_updates": intervention_updates,
        },
    )


@login_required
def prediction_run_list(request):
    runs = PredictionRun.objects.visible_to(request.user).select_related(
        "snapshot__course_offering",
        "model_version",
        "threshold_version",
        "created_by",
    )
    return render(
        request,
        "warnings/prediction_run_list.html",
        {"runs": runs},
    )
