from django.urls import path

from . import views

urlpatterns = [
    path("", views.report_dashboard, name="report-dashboard"),
    path(
        "warnings.csv",
        views.warning_report_export,
        name="report-warning-export",
    ),
]
