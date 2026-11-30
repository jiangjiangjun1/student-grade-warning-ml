from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from .models import ModelVersion
from .services import ModelActivationError, activate_model


def _is_admin(user):
    profile = getattr(user, "profile", None)
    return user.is_superuser or (profile and profile.role == "ADMIN")


@login_required
def model_center(request):
    if not _is_admin(request.user):
        raise PermissionDenied
    if request.method == "POST":
        version = get_object_or_404(
            ModelVersion,
            pk=request.POST.get("model_id"),
        )
        try:
            activate_model(version, request.user)
        except ModelActivationError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "模型已启用。")
        return redirect("model-center")
    versions = ModelVersion.objects.select_related("created_by")
    return render(
        request,
        "models/model_center.html",
        {
            "models": versions,
            "active_model": versions.filter(state="ACTIVE").first(),
        },
    )
