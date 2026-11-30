from django.urls import path

from . import views

urlpatterns = [
    path("", views.my_courses, name="my-courses"),
]
