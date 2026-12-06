"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path

from accounts.views import (
    dashboard,
    edit_teacher_account,
    management_dashboard,
)
from accounts.forms import StyledAuthenticationForm
from .views import health

urlpatterns = [
    path("", dashboard, name="teacher-dashboard"),
    path(
        "login/",
        LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=StyledAuthenticationForm,
        ),
        name="login",
    ),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("health/", health, name="health"),
    path("courses/", include("academics.urls")),
    path("management/", management_dashboard, name="admin-management"),
    path(
        "management/teachers/<int:user_id>/edit/",
        edit_teacher_account,
        name="admin-teacher-edit",
    ),
    path("imports/", include("data_imports.urls")),
    path("features/", include("features.urls")),
    path("models/", include("models.urls")),
    path("warnings/", include("warning_center.urls")),
    path("interventions/", include("interventions.urls")),
    path("reports/", include("reports.urls")),
    path("admin/", admin.site.urls),
]
