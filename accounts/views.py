from collections import Counter

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from academics.models import Course, CourseOffering, Enrollment, Term
from followups.models import EvaluationResult
from interventions.models import InterventionCase
from models.models import ModelVersion
from warning_center.models import PredictionRecord

from .forms import TeacherAccountEditForm, TeacherAccountForm
from .services import (
    AccountManagementError,
    create_teacher_account,
    delete_teacher_account,
    restore_teacher_account,
    toggle_teacher_account,
    update_teacher_account,
)


def _is_admin(user):
    profile = getattr(user, "profile", None)
    return user.is_superuser or (profile and profile.role == "ADMIN")


@login_required
def dashboard(request):
    admin_view = _is_admin(request.user)
    offerings = CourseOffering.objects.visible_to(request.user).select_related(
        "term",
        "course",
        "teacher",
    )
    warnings = PredictionRecord.objects.visible_to(request.user)
    interventions = InterventionCase.objects.visible_to(request.user)
    risk_counts = Counter(warnings.values_list("risk_level", flat=True))
    intervention_counts = Counter(
        interventions.values_list("status", flat=True)
    )
    active_model = ModelVersion.objects.filter(state="ACTIVE").first()
    active_metrics = (
        (active_model.metrics.get("test") or active_model.metrics.get("validation"))
        if active_model
        else None
    )
    latest_evaluation = EvaluationResult.objects.visible_to(
        request.user
    ).first()
    intervention_total = sum(intervention_counts.values())
    closed_interventions = (
        intervention_counts.get("COMPLETED", 0)
        + intervention_counts.get("FOLLOWED_UP", 0)
    )
    risk_total = sum(
        risk_counts.get(level, 0)
        for level in ("RED", "YELLOW", "BLUE", "INSUFFICIENT")
    )
    risk_percentages = {
        level: (risk_counts.get(level, 0) / risk_total * 100 if risk_total else 0)
        for level in ("RED", "YELLOW", "BLUE", "INSUFFICIENT")
    }
    context = {
        "admin_view": admin_view,
        "offering_count": offerings.count(),
        "student_count": Enrollment.objects.filter(
            course_offering__in=offerings,
            student__status="ACTIVE",
        ).values("student_id").distinct().count(),
        "risk_counts": risk_counts,
        "risk_percentages": risk_percentages,
        "red_count": risk_counts.get("RED", 0),
        "risk_total": risk_total,
        "risk_yellow_end": (
            risk_percentages["RED"] + risk_percentages["YELLOW"]
        ),
        "pending_count": intervention_counts.get("PENDING", 0),
        "in_progress_count": intervention_counts.get("IN_PROGRESS", 0),
        "completed_count": intervention_counts.get("COMPLETED", 0),
        "followed_up_count": intervention_counts.get("FOLLOWED_UP", 0),
        "intervention_total": intervention_total,
        "closure_rate": (
            closed_interventions / intervention_total
            if intervention_total
            else 0
        ),
        "active_model": active_model,
        "active_model_recall": (
            active_metrics.get("recall") if active_metrics else None
        ),
        "latest_evaluation": latest_evaluation,
        "recent_warnings": warnings.select_related(
            "enrollment__student",
            "run__snapshot__course_offering__course",
        ).order_by("-probability")[:5],
        "recent_offerings": offerings.annotate(
            enrollment_count=Count("enrollments")
        ).order_by("term__code", "course__code")[:6],
    }
    return render(request, "accounts/dashboard.html", context)


@login_required
def management_dashboard(request):
    if not _is_admin(request.user):
        raise PermissionDenied
    form = TeacherAccountForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_teacher":
            form = TeacherAccountForm(request.POST)
            if form.is_valid():
                try:
                    user = create_teacher_account(
                        actor=request.user,
                        username=form.cleaned_data["username"],
                        display_name=form.cleaned_data["display_name"],
                        password=form.cleaned_data["password1"],
                        is_active=form.cleaned_data["is_active"],
                    )
                except AccountManagementError as error:
                    messages.error(request, str(error))
                else:
                    messages.success(
                        request,
                        f"教师账号 {user.username} 已创建。",
                    )
                    return redirect("admin-management")
        elif action == "toggle_active":
            try:
                user = toggle_teacher_account(
                    actor=request.user,
                    user_id=request.POST.get("user_id"),
                )
            except AccountManagementError as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    f"教师账号 {user.username} 已"
                    f"{'启用' if user.is_active else '停用'}。",
                )
            return redirect("admin-management")
        elif action == "delete_teacher":
            try:
                user = delete_teacher_account(
                    actor=request.user,
                    user_id=request.POST.get("user_id"),
                )
            except AccountManagementError as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    f"教师账号 {user.username} 已删除。",
                )
            return redirect("admin-management")
        elif action == "restore_teacher":
            try:
                user = restore_teacher_account(
                    actor=request.user,
                    user_id=request.POST.get("user_id"),
                )
            except AccountManagementError as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    f"教师账号 {user.username} 已恢复，请按需启用。",
                )
            return redirect("admin-management")
    account_status = request.GET.get("account_status", "current")
    user_total = get_user_model().objects.count()
    users = get_user_model().objects.select_related("profile")
    if account_status == "active":
        users = users.filter(
            is_active=True,
            profile__deleted_at__isnull=True,
        )
    elif account_status == "disabled":
        users = users.filter(
            is_active=False,
            profile__deleted_at__isnull=True,
        )
    elif account_status == "deleted":
        users = users.filter(profile__deleted_at__isnull=False)
    elif account_status == "current":
        users = users.filter(profile__deleted_at__isnull=True)
    else:
        account_status = "current"
        users = users.filter(profile__deleted_at__isnull=True)
    users = users.order_by("username")
    return render(
        request,
        "accounts/management.html",
        {
            "users": users,
            "user_total": user_total,
            "form": form,
            "account_status": account_status,
            "terms": Term.objects.order_by("-start_date"),
            "courses": Course.objects.order_by("code"),
            "offerings": CourseOffering.objects.select_related(
                "term",
                "course",
                "teacher",
            ).order_by("term__code", "course__code"),
        },
    )


@login_required
def edit_teacher_account(request, user_id):
    if not _is_admin(request.user):
        raise PermissionDenied
    User = get_user_model()
    user = get_object_or_404(
        User.objects.select_related("profile"),
        pk=user_id,
        profile__role="TEACHER",
        profile__deleted_at__isnull=True,
    )
    initial = {
        "display_name": (
            f"{user.first_name}{user.last_name}".strip()
            or user.get_username()
        ),
        "is_active": user.is_active,
    }
    form = TeacherAccountEditForm(
        request.POST or None,
        user=user,
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        try:
            user = update_teacher_account(
                actor=request.user,
                user_id=user.pk,
                display_name=form.cleaned_data["display_name"],
                is_active=form.cleaned_data["is_active"],
                password=form.cleaned_data["password1"] or None,
            )
        except AccountManagementError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                f"教师账号 {user.username} 已更新。",
            )
            return redirect("admin-management")
    return render(
        request,
        "accounts/teacher_edit.html",
        {"form": form, "teacher": user},
    )
