from django.contrib.auth import get_user_model
from django.db import transaction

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
    _ensure_admin(actor)
    User = get_user_model()
    user = User.objects.select_related("profile").filter(pk=user_id).first()
    if user is None or not hasattr(user, "profile"):
        raise AccountManagementError("教师账号不存在")
    if user.profile.role != UserProfile.Role.TEACHER:
        raise AccountManagementError("只能启停教师账号")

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


def _ensure_admin(actor):
    profile = getattr(actor, "profile", None)
    if not (
        getattr(actor, "is_superuser", False)
        or (profile and profile.role == UserProfile.Role.ADMIN)
    ):
        raise AccountManagementError("只有教务管理员可以管理账号")
