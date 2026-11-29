from django.conf import settings
from django.db import models
from django.db.models import Q


class ModelVersion(models.Model):
    class Algorithm(models.TextChoices):
        LOGISTIC_REGRESSION = "LOGISTIC_REGRESSION", "逻辑回归"
        RANDOM_FOREST = "RANDOM_FOREST", "随机森林"
        XGBOOST = "XGBOOST", "XGBoost"

    class State(models.TextChoices):
        DRAFT = "DRAFT", "草稿"
        EVALUATED = "EVALUATED", "已评估"
        ACTIVE = "ACTIVE", "已启用"
        RETIRED = "RETIRED", "已停用"

    algorithm = models.CharField(max_length=32, choices=Algorithm.choices)
    state = models.CharField(
        max_length=16,
        choices=State.choices,
        default=State.DRAFT,
    )
    artifact = models.FileField(upload_to="model_artifacts/%Y/%m/%d")
    dataset_version = models.CharField(max_length=64)
    data_fingerprint = models.CharField(max_length=64)
    split_fingerprint = models.CharField(max_length=64)
    feature_schema_version = models.CharField(max_length=32)
    hyperparameters = models.JSONField(default=dict)
    metrics = models.JSONField(default=dict)
    class_balance = models.JSONField(default=dict)
    training_rows = models.PositiveIntegerField(default=0)
    validation_rows = models.PositiveIntegerField(default=0)
    test_rows = models.PositiveIntegerField(default=0)
    is_selected = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="model_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["state"],
                condition=Q(state="ACTIVE"),
                name="single_active_model_version",
            )
        ]

    def __str__(self):
        return f"{self.get_algorithm_display()} ({self.state})"
