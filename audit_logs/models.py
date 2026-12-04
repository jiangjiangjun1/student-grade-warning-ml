from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    class Action(models.TextChoices):
        IMPORT = "IMPORT", "数据导入"
        MODEL_ACTIVATED = "MODEL_ACTIVATED", "模型启用"
        PREDICTION = "PREDICTION", "批量预测"
        INTERVENTION = "INTERVENTION", "干预更新"
        FOLLOWUP = "FOLLOWUP", "期末回验"
        EXPORT = "EXPORT", "报表导出"
        ACCOUNT = "ACCOUNT", "账号管理"

    class Result(models.TextChoices):
        SUCCESS = "SUCCESS", "成功"
        DUPLICATE = "DUPLICATE", "幂等复用"
        FAILED = "FAILED", "失败"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    result = models.CharField(
        max_length=16,
        choices=Result.choices,
        default=Result.SUCCESS,
    )
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["action", "created_at"],
                name="audit_action_created_idx",
            ),
            models.Index(
                fields=["object_type", "object_id"],
                name="audit_object_idx",
            ),
        ]

    def __str__(self):
        return f"{self.action} {self.object_type}#{self.object_id}"

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Audit events are append-only")
        return super().save(*args, **kwargs)
