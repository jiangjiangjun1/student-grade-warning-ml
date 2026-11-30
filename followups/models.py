from django.conf import settings
from django.db import models


class EvaluationResultQuerySet(models.QuerySet):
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
                prediction_run__snapshot__course_offering__teacher=user
            )
        return self.none()


class EvaluationResult(models.Model):
    prediction_run = models.ForeignKey(
        "warnings.PredictionRun",
        on_delete=models.PROTECT,
        related_name="evaluations",
    )
    followup_batch = models.ForeignKey(
        "data_imports.DatasetBatch",
        on_delete=models.PROTECT,
        related_name="evaluation_results",
    )
    metrics = models.JSONField(default=dict)
    intervention_summary = models.JSONField(default=dict)
    matched_count = models.PositiveIntegerField(default=0)
    excluded_insufficient_count = models.PositiveIntegerField(default=0)
    unmatched_prediction_count = models.PositiveIntegerField(default=0)
    unmatched_followup_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="evaluation_results",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = EvaluationResultQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["prediction_run", "followup_batch"],
                name="unique_prediction_followup_evaluation",
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Evaluation results are immutable")
        return super().save(*args, **kwargs)
