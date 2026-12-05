from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import transaction

from audit_logs.models import AuditEvent
from audit_logs.services import record_audit
from warning_center.models import PredictionRecord

from .models import InterventionCase, InterventionUpdate

STATUS_FLOW = (
    InterventionCase.Status.PENDING,
    InterventionCase.Status.IN_PROGRESS,
    InterventionCase.Status.COMPLETED,
    InterventionCase.Status.FOLLOWED_UP,
)

ALLOWED_TRANSITIONS = {
    InterventionCase.Status.PENDING: (
        InterventionCase.Status.IN_PROGRESS,
        InterventionCase.Status.CANCELLED,
    ),
    InterventionCase.Status.IN_PROGRESS: (
        InterventionCase.Status.COMPLETED,
        InterventionCase.Status.CANCELLED,
    ),
    InterventionCase.Status.COMPLETED: (),
    InterventionCase.Status.FOLLOWED_UP: (),
    InterventionCase.Status.CANCELLED: (),
}

ACTION_LABELS = {
    InterventionCase.Status.IN_PROGRESS: "开始干预",
    InterventionCase.Status.COMPLETED: "完成干预",
    InterventionCase.Status.CANCELLED: "取消干预",
}


class InterventionError(Exception):
    pass


class InterventionAccessDenied(InterventionError):
    pass


class InvalidInterventionTransition(InterventionError):
    pass


class InterventionValidationError(InterventionError):
    pass


def allowed_transition_targets(current_status):
    return ALLOWED_TRANSITIONS.get(current_status, ())


@dataclass(frozen=True)
class InterventionResult:
    case: InterventionCase
    created: bool


def acknowledge_warning(prediction_id, actor):
    prediction = PredictionRecord.objects.visible_to(actor).filter(
        pk=prediction_id
    ).select_related(
        "run__snapshot__course_offering__teacher"
    ).first()
    if prediction is None:
        raise InterventionAccessDenied("无权访问该预警")
    owner = prediction.run.snapshot.course_offering.teacher
    with transaction.atomic():
        case, created = InterventionCase.objects.get_or_create(
            prediction=prediction,
            defaults={
                "owner": owner,
                "created_by": actor,
                "status": InterventionCase.Status.PENDING,
            },
        )
        if created:
            InterventionUpdate.objects.create(
                case=case,
                actor=actor,
                action=InterventionUpdate.Action.CREATED,
                from_status="",
                to_status=InterventionCase.Status.PENDING,
                measure_summary="已确认预警",
            )
            _audit_intervention(actor, case, "CREATED")
    return InterventionResult(case, created)


def record_intervention(
    case_id,
    actor,
    *,
    target_status,
    measure_summary="",
    planned_review_date=None,
    progress="",
    reason="",
):
    case = InterventionCase.objects.visible_to(actor).filter(pk=case_id).first()
    if case is None:
        raise InterventionAccessDenied("无权访问该干预案例")
    if target_status not in InterventionCase.Status.values:
        raise InterventionValidationError("无效的干预状态")
    if target_status == InterventionCase.Status.FOLLOWED_UP:
        raise InvalidInterventionTransition("已回验状态只能由回验流程设置")
    if target_status == InterventionCase.Status.CANCELLED and not reason.strip():
        raise InterventionValidationError("取消干预必须填写原因")
    if target_status in {
        InterventionCase.Status.IN_PROGRESS,
        InterventionCase.Status.COMPLETED,
    } and not measure_summary.strip():
        raise InterventionValidationError("必须填写干预措施")

    if target_status not in allowed_transition_targets(case.status):
        raise InvalidInterventionTransition(
            f"不允许从 {case.status} 转为 {target_status}"
        )

    previous_status = case.status
    with transaction.atomic():
        case.status = target_status
        if measure_summary.strip():
            case.measure_summary = measure_summary.strip()
        if planned_review_date is not None:
            case.planned_review_date = planned_review_date
        if target_status == InterventionCase.Status.CANCELLED:
            case.cancel_reason = reason.strip()
        case.save()
        InterventionUpdate.objects.create(
            case=case,
            actor=actor,
            action=InterventionUpdate.Action.STATUS_CHANGE,
            from_status=previous_status,
            to_status=target_status,
            measure_summary=measure_summary.strip(),
            progress=progress.strip(),
            reason=reason.strip(),
        )
        _audit_intervention(
            actor,
            case,
            "STATUS_CHANGE",
            from_status=previous_status,
            to_status=target_status,
        )
    return InterventionResult(case, created=False)


def reassign_intervention_case(case_id, actor, new_owner, reason):
    profile = getattr(actor, "profile", None)
    if not (
        getattr(actor, "is_superuser", False)
        or (profile and profile.role == "ADMIN")
    ):
        raise InterventionAccessDenied("只有教务管理者可以重分派干预")
    if not reason.strip():
        raise InterventionValidationError("重分派必须填写原因")
    if not getattr(new_owner, "is_active", False):
        raise InterventionValidationError("新负责人账号已停用")
    User = get_user_model()
    if not User.objects.filter(pk=new_owner.pk, is_active=True).exists():
        raise InterventionValidationError("新负责人不存在")
    case = InterventionCase.objects.filter(pk=case_id).first()
    if case is None:
        raise InterventionAccessDenied("干预案例不存在")

    previous_owner_id = case.owner_id
    with transaction.atomic():
        case.owner = new_owner
        case.save(update_fields=["owner", "updated_at"])
        InterventionUpdate.objects.create(
            case=case,
            actor=actor,
            action=InterventionUpdate.Action.REASSIGNED,
            from_status=case.status,
            to_status=case.status,
            reason=reason.strip(),
            details={
                "previous_owner_id": previous_owner_id,
                "new_owner_id": new_owner.pk,
            },
        )
        _audit_intervention(
            actor,
            case,
            "REASSIGNED",
            previous_owner_id=previous_owner_id,
            new_owner_id=new_owner.pk,
        )
    return InterventionResult(case, created=False)


def _audit_intervention(actor, case, action, **details):
    record_audit(
        actor=actor,
        action=AuditEvent.Action.INTERVENTION,
        object_type="InterventionCase",
        object_id=case.pk,
        details={"action": action, **details},
    )
