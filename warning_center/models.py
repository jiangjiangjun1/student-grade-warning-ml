from django.conf import settings
from django.db import models


class ThresholdVersion(models.Model):
    class State(models.TextChoices):
        DRAFT = "DRAFT", "草稿"
        ACTIVE = "ACTIVE", "已启用"
        RETIRED = "RETIRED", "已停用"

    version = models.CharField(max_length=32, unique=True)
    red_threshold = models.DecimalField(max_digits=5, decimal_places=4)
    yellow_threshold = models.DecimalField(max_digits=5, decimal_places=4)
    blue_threshold = models.DecimalField(max_digits=5, decimal_places=4)
    state = models.CharField(
        max_length=16,
        choices=State.choices,
        default=State.DRAFT,
    )
    rationale = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["state"],
                condition=models.Q(state="ACTIVE"),
                name="single_active_threshold_version",
            )
        ]

    def __str__(self):
        return self.version


class PredictionRunQuerySet(models.QuerySet):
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
            return self.filter(snapshot__course_offering__teacher=user)
        return self.none()


class PredictionRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "QUEUED", "排队中"
        RUNNING = "RUNNING", "运行中"
        SUCCEEDED = "SUCCEEDED", "已成功"
        FAILED = "FAILED", "失败"

    snapshot = models.ForeignKey(
        "features.FeatureSnapshot",
        on_delete=models.PROTECT,
        related_name="prediction_runs",
    )
    model_version = models.ForeignKey(
        "models.ModelVersion",
        on_delete=models.PROTECT,
        related_name="prediction_runs",
    )
    threshold_version = models.ForeignKey(
        ThresholdVersion,
        on_delete=models.PROTECT,
        related_name="prediction_runs",
    )
    request_key = models.CharField(max_length=128, unique=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.QUEUED,
    )
    error_summary = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="prediction_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    objects = PredictionRunQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"PredictionRun #{self.pk} ({self.status})"


class PredictionRecordQuerySet(models.QuerySet):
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
                run__snapshot__course_offering__teacher=user
            )
        return self.none()


class PredictionRecord(models.Model):
    class RiskLevel(models.TextChoices):
        RED = "RED", "高风险"
        YELLOW = "YELLOW", "中风险"
        BLUE = "BLUE", "轻度关注"
        NONE = "NONE", "无预警"
        INSUFFICIENT = "INSUFFICIENT", "数据不足"

    run = models.ForeignKey(
        PredictionRun,
        on_delete=models.PROTECT,
        related_name="records",
    )
    feature_record = models.ForeignKey(
        "features.FeatureRecord",
        on_delete=models.PROTECT,
        related_name="predictions",
    )
    enrollment = models.ForeignKey(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="predictions",
    )
    model_version = models.ForeignKey(
        "models.ModelVersion",
        on_delete=models.PROTECT,
        related_name="prediction_records",
    )
    threshold_version = models.ForeignKey(
        ThresholdVersion,
        on_delete=models.PROTECT,
        related_name="prediction_records",
    )
    probability = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        null=True,
        blank=True,
    )
    risk_level = models.CharField(max_length=16, choices=RiskLevel.choices)
    top_factors = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = PredictionRecordQuerySet.as_manager()

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "feature_record"],
                name="unique_prediction_feature_record",
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Prediction records are append-only")
        return super().save(*args, **kwargs)
