from django.conf import settings
from django.db import models


class InterventionCaseQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not getattr(user, "is_authenticated", False) or not user.is_active:
            return self.none()
        if user.is_superuser:
            return self
        profile = getattr(user, "profile", None)
        if profile is None:
            return self.none()
        if profile.role == "ADMIN":
            return self
        if profile.role == "TEACHER":
            return self.filter(
                models.Q(owner=user)
                | models.Q(
                    prediction__run__snapshot__course_offering__teacher=user
                )
            )
        return self.none()


class InterventionCase(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "待处理"
        IN_PROGRESS = "IN_PROGRESS", "进行中"
        COMPLETED = "COMPLETED", "已完成"
        FOLLOWED_UP = "FOLLOWED_UP", "已回验"
        CANCELLED = "CANCELLED", "已取消"

    prediction = models.OneToOneField(
        "warnings.PredictionRecord",
        on_delete=models.PROTECT,
        related_name="intervention",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="intervention_cases",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_intervention_cases",
    )
    measure_summary = models.TextField(blank=True)
    planned_review_date = models.DateField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = InterventionCaseQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"干预案例 #{self.pk} ({self.status})"


class InterventionUpdate(models.Model):
    class Action(models.TextChoices):
        CREATED = "CREATED", "创建"
        STATUS_CHANGE = "STATUS_CHANGE", "状态更新"
        REASSIGNED = "REASSIGNED", "重分派"
        COMMENT = "COMMENT", "补充说明"

    case = models.ForeignKey(
        InterventionCase,
        on_delete=models.PROTECT,
        related_name="updates",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="intervention_updates",
    )
    action = models.CharField(max_length=16, choices=Action.choices)
    from_status = models.CharField(
        max_length=16,
        choices=InterventionCase.Status.choices,
        blank=True,
    )
    to_status = models.CharField(
        max_length=16,
        choices=InterventionCase.Status.choices,
    )
    measure_summary = models.TextField(blank=True)
    progress = models.TextField(blank=True)
    reason = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Intervention updates are append-only")
        return super().save(*args, **kwargs)
