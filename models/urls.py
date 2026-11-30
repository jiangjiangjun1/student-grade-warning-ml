from django.urls import path

from . import views

urlpatterns = [
    path("", views.model_center, name="model-center"),
]
