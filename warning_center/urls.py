from django.urls import path

from . import views

urlpatterns = [
    path("", views.warning_list, name="warning-list"),
    path("runs/", views.prediction_run_list, name="prediction-run-list"),
    path("<int:pk>/", views.warning_detail, name="warning-detail"),
]
