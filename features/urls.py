from django.urls import path

from . import views

urlpatterns = [
    path("", views.snapshot_list, name="feature-snapshot-list"),
    path("<int:pk>/", views.snapshot_detail, name="feature-snapshot-detail"),
]
