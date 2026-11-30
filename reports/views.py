from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render

from .services import build_report_context, warning_report_csv


@login_required
def report_dashboard(request):
    return render(
        request,
        "reports/report_dashboard.html",
        build_report_context(request.user),
    )


@login_required
def warning_report_export(request):
    response = HttpResponse(
        warning_report_csv(request.user),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = (
        'attachment; filename="warning-report.csv"'
    )
    return response
