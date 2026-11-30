from django.urls import path

from . import views

urlpatterns = [
    path("", views.intervention_list, name="intervention-list"),
    path("<int:pk>/", views.intervention_detail, name="intervention-detail"),
    path(
        "acknowledge/<int:prediction_id>/",
        views.acknowledge,
        name="intervention-acknowledge",
    ),
]
