from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import PredictionRecord


@login_required
def warning_list(request):
    warnings = PredictionRecord.objects.visible_to(request.user).select_related(
        "enrollment__student",
        "run__snapshot__course_offering__course",
        "run__snapshot__course_offering__term",
        "feature_record",
    )
    risk_level = request.GET.get("risk")
    if risk_level in PredictionRecord.RiskLevel.values:
        warnings = warnings.filter(risk_level=risk_level)
    offering_id = request.GET.get("offering")
    if offering_id:
        warnings = warnings.filter(
            run__snapshot__course_offering_id=offering_id
        )
    warnings = warnings.order_by("-probability", "pk")
    return render(request, "warnings/warning_list.html", {"warnings": warnings})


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
    return render(request, "warnings/warning_detail.html", {"warning": warning})
