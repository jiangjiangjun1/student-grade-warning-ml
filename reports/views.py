from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render

from audit_logs.models import AuditEvent
from audit_logs.services import record_audit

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
    content = warning_report_csv(request.user)
    record_audit(
        actor=request.user,
        action=AuditEvent.Action.EXPORT,
        object_type="WarningReport",
        details={
            "scope": (
                "ADMIN"
                if request.user.is_superuser
                or getattr(getattr(request.user, "profile", None), "role", "") == "ADMIN"
                else "TEACHER"
            ),
            "row_count": max(len(content.splitlines()) - 1, 0),
        },
    )
    response = HttpResponse(
        content,
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = (
        'attachment; filename="warning-report.csv"'
    )
    return response
