from .models import AuditEvent


def record_audit(
    *,
    actor,
    action,
    object_type,
    object_id="",
    result=AuditEvent.Result.SUCCESS,
    details=None,
):
    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        result=result,
        object_type=object_type,
        object_id=str(object_id) if object_id != "" else "",
        details=details or {},
    )
