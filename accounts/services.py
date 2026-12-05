from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from audit_logs.models import AuditEvent
from audit_logs.services import record_audit

from .models import UserProfile


class AccountManagementError(Exception):
    pass


def create_teacher_account(*, actor, username, display_name, password, is_active):
    _ensure_admin(actor)
    User = get_user_model()
    with transaction.atomic():
        user = User.objects.create_user(
            username=username,
            password=password,
            first_name=display_name,
            is_active=is_active,
        )
        UserProfile.objects.create(user=user, role=UserProfile.Role.TEACHER)
        record_audit(
            actor=actor,
            action=AuditEvent.Action.ACCOUNT,
            object_type="User",
            object_id=user.pk,
            details={
                "action": "CREATED",
                "username": user.username,
                "display_name": display_name,
                "is_active": user.is_active,
            },
        )
    return user


def toggle_teacher_account(*, actor, user_id):
    with transaction.atomic():
        profile = _locked_teacher(actor=actor, user_id=user_id)
        if profile.deleted_at is not None:
            raise AccountManagementError("已删除账号不能启停")
        user = profile.user
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        record_audit(
            actor=actor,
            action=AuditEvent.Action.ACCOUNT,
            object_type="User",
            object_id=user.pk,
            details={
                "action": "ENABLED" if user.is_active else "DISABLED",
                "username": user.username,
            },
        )
    return user


def update_teacher_account(
    *,
    actor,
    user_id,
    display_name,
    is_active,
    password=None,
):
    with transaction.atomic():
        profile = _locked_teacher(actor=actor, user_id=user_id)
        if profile.deleted_at is not None:
            raise AccountManagementError("已删除账号不能编辑")
        user = profile.user
        previous_name = user.first_name
        user.first_name = display_name.strip()
        user.last_name = ""
        user.is_active = is_active
        update_fields = ["first_name", "last_name", "is_active"]
        if password:
            try:
                validate_password(password, user)
            except ValidationError as error:
                raise AccountManagementError(
                    "；".join(error.messages)
                ) from error
            user.set_password(password)
            update_fields.append("password")
        user.save(update_fields=update_fields)
        record_audit(
            actor=actor,
            action=AuditEvent.Action.ACCOUNT,
            object_type="User",
            object_id=user.pk,
            details={
                "action": "UPDATED",
                "username": user.username,
                "previous_display_name": previous_name,
                "display_name": user.first_name,
                "is_active": user.is_active,
                "password_reset": bool(password),
            },
        )
    return user


def delete_teacher_account(*, actor, user_id):
    with transaction.atomic():
        profile = _locked_teacher(actor=actor, user_id=user_id)
        if profile.deleted_at is not None:
            raise AccountManagementError("教师账号已经删除")
        user = profile.user
        user.is_active = False
        user.save(update_fields=["is_active"])
        profile.deleted_at = timezone.now()
        profile.deleted_by = actor
        profile.save(update_fields=["deleted_at", "deleted_by"])
        record_audit(
            actor=actor,
            action=AuditEvent.Action.ACCOUNT,
            object_type="User",
            object_id=user.pk,
            details={
                "action": "DELETED",
                "username": user.username,
            },
        )
    return user


def restore_teacher_account(*, actor, user_id):
    with transaction.atomic():
        profile = _locked_teacher(actor=actor, user_id=user_id)
        if profile.deleted_at is None:
            raise AccountManagementError("教师账号未删除")
        profile.deleted_at = None
        profile.deleted_by = None
        profile.save(update_fields=["deleted_at", "deleted_by"])
        user = profile.user
        user.is_active = False
        user.save(update_fields=["is_active"])
        record_audit(
            actor=actor,
            action=AuditEvent.Action.ACCOUNT,
            object_type="User",
            object_id=user.pk,
            details={
                "action": "RESTORED",
                "username": user.username,
            },
        )
    return user


def _locked_teacher(*, actor, user_id):
    _ensure_admin(actor)
    profile = (
        UserProfile.objects.select_for_update()
        .select_related("user")
        .filter(
            user_id=user_id,
            role=UserProfile.Role.TEACHER,
        )
        .first()
    )
    if profile is None:
        raise AccountManagementError("教师账号不存在")
    return profile


def _ensure_admin(actor):
    profile = getattr(actor, "profile", None)
    if not (
        getattr(actor, "is_superuser", False)
        or (profile and profile.role == UserProfile.Role.ADMIN)
    ):
        raise AccountManagementError("只有教务管理员可以管理账号")
