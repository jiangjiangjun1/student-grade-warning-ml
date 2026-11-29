from django.conf import settings
from django.db import models


class FeatureSnapshotQuerySet(models.QuerySet):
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
            return self.filter(course_offering__teacher=user)
        return self.none()


class FeatureSnapshot(models.Model):
    class Status(models.TextChoices):
        BUILDING = "BUILDING", "构建中"
        READY = "READY", "就绪"
        FAILED = "FAILED", "构建失败"

    batch = models.ForeignKey(
        "data_imports.DatasetBatch",
        on_delete=models.PROTECT,
        related_name="feature_snapshots",
    )
    course_offering = models.ForeignKey(
        "academics.CourseOffering",
        on_delete=models.PROTECT,
        related_name="feature_snapshots",
    )
    cutoff_at = models.DateTimeField()
    schema_version = models.CharField(max_length=32)
    feature_names = models.JSONField(default=list)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.BUILDING,
    )
    record_count = models.PositiveIntegerField(default=0)
    error_summary = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="feature_snapshots",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = FeatureSnapshotQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "course_offering", "cutoff_at", "schema_version"],
                name="unique_feature_snapshot_version",
            )
        ]
        indexes = [
            models.Index(
                fields=["course_offering", "status"],
                name="feature_snapshot_status_idx",
            )
        ]

    def __str__(self):
        return f"{self.course_offering} @ {self.cutoff_at}"


class FeatureRecord(models.Model):
    snapshot = models.ForeignKey(
        FeatureSnapshot,
        on_delete=models.PROTECT,
        related_name="records",
    )
    enrollment = models.ForeignKey(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="feature_records",
    )
    features = models.JSONField(default=dict)
    completeness = models.DecimalField(max_digits=5, decimal_places=4)
    is_insufficient = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["snapshot", "enrollment"],
                name="unique_feature_record_in_snapshot",
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Feature records are append-only")
        return super().save(*args, **kwargs)
