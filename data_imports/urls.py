from django.urls import path

from . import views

urlpatterns = [
    path("", views.batch_list, name="import-batch-list"),
    path("upload/", views.upload_dataset, name="import-upload"),
    path(
        "template/<str:import_type>/",
        views.download_template,
        name="import-template",
    ),
    path(
        "batches/<int:pk>/",
        views.batch_detail,
        name="import-batch-detail",
    ),
]
