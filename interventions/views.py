from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .models import InterventionCase
from .services import (
    ACTION_LABELS,
    STATUS_FLOW,
    InterventionError,
    acknowledge_warning,
    allowed_transition_targets,
    record_intervention,
)


@login_required
def intervention_list(request):
    cases = InterventionCase.objects.visible_to(request.user).select_related(
        "prediction__run__snapshot__course_offering",
        "prediction__enrollment__student",
        "owner",
    )
    requested_status = request.GET.get("status")
    if requested_status in InterventionCase.Status.values:
        cases = cases.filter(status=requested_status)
    return render(
        request,
        "interventions/intervention_list.html",
        {"cases": cases},
    )


@login_required
def intervention_detail(request, pk):
    case = get_object_or_404(
        InterventionCase.objects.visible_to(request.user).select_related(
            "prediction__run__snapshot__course_offering",
            "prediction__enrollment__student",
            "owner",
        ),
        pk=pk,
    )
    if request.method == "POST":
        try:
            record_intervention(
                case.pk,
                request.user,
                target_status=request.POST.get("target_status", ""),
                measure_summary=request.POST.get("measure_summary", ""),
                planned_review_date=request.POST.get("planned_review_date") or None,
                progress=request.POST.get("progress", ""),
                reason=request.POST.get("reason", ""),
            )
            messages.success(request, "干预记录已更新。")
            return redirect("intervention-detail", pk=case.pk)
        except InterventionError as exc:
            messages.error(request, str(exc))
    status_steps = [
        {
            "value": status,
            "label": InterventionCase.Status(status).label,
        }
        for status in STATUS_FLOW
    ]
    current_step = (
        STATUS_FLOW.index(case.status) + 1
        if case.status in STATUS_FLOW
        else 0
    )
    action_options = [
        {
            "target": target,
            "label": ACTION_LABELS[target],
            "is_cancel": target == InterventionCase.Status.CANCELLED,
        }
        for target in allowed_transition_targets(case.status)
    ]
    return render(
        request,
        "interventions/intervention_detail.html",
        {
            "case": case,
            "updates": case.updates.select_related("actor"),
            "status_steps": status_steps,
            "current_step": current_step,
            "action_options": action_options,
        },
    )


@login_required
def acknowledge(request, prediction_id):
    if request.method != "POST":
        return redirect("warning-list")
    try:
        result = acknowledge_warning(prediction_id, request.user)
    except InterventionError as exc:
        messages.error(request, str(exc))
        return redirect("warning-list")
    return redirect("intervention-detail", pk=result.case.pk)
