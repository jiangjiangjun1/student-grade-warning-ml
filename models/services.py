from django.db import transaction

from audit_logs.models import AuditEvent
from audit_logs.services import record_audit

from .models import ModelVersion


class ModelActivationError(Exception):
    pass


def activate_model(model_version, actor):
    profile = getattr(actor, "profile", None)
    if not (
        getattr(actor, "is_superuser", False)
        or (profile and profile.role == "ADMIN")
    ):
        raise ModelActivationError("只有教务管理者可以启用模型")
    current_state = ModelVersion.objects.values_list(
        "state",
        flat=True,
    ).get(pk=model_version.pk)
    if current_state not in {
        ModelVersion.State.EVALUATED,
        ModelVersion.State.RETIRED,
    }:
        raise ModelActivationError("只有已评估或已停用模型可以启用")
    if not model_version.artifact or not model_version.metrics:
        raise ModelActivationError("模型产物或指标不完整")

    previous_state = current_state
    with transaction.atomic():
        ModelVersion.objects.filter(state=ModelVersion.State.ACTIVE).update(
            state=ModelVersion.State.RETIRED
        )
        ModelVersion.objects.filter(is_selected=True).exclude(
            pk=model_version.pk
        ).update(is_selected=False)
        model_version.state = ModelVersion.State.ACTIVE
        model_version.is_selected = True
        model_version.save(update_fields=["state", "is_selected"])
        record_audit(
            actor=actor,
            action=AuditEvent.Action.MODEL_ACTIVATED,
            object_type="ModelVersion",
            object_id=model_version.pk,
            details={
                "algorithm": model_version.algorithm,
                "dataset_version": model_version.dataset_version,
                "data_fingerprint": model_version.data_fingerprint,
                "previous_state": previous_state,
            },
        )
    return model_version
