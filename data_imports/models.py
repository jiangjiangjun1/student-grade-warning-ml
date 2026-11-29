from django.conf import settings
from django.db import models


class DatasetBatchQuerySet(models.QuerySet):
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
            return self.filter(uploaded_by=user)
        return self.none()


class DatasetBatch(models.Model):
    class ImportType(models.TextChoices):
        PROCESS = "PROCESS", "过程数据"
        HISTORICAL_OUTCOME = "HISTORICAL_OUTCOME", "历史结果"
        FOLLOW_UP = "FOLLOW_UP", "期末回验"

    class Status(models.TextChoices):
        UPLOADED = "UPLOADED", "已上传"
        VALIDATING = "VALIDATING", "校验中"
        VALIDATED = "VALIDATED", "校验通过"
        VALIDATION_FAILED = "VALIDATION_FAILED", "校验失败"
        FEATURE_BUILDING = "FEATURE_BUILDING", "构建特征中"
        FEATURE_READY = "FEATURE_READY", "特征已就绪"
        FEATURE_FAILED = "FEATURE_FAILED", "特征构建失败"

    import_type = models.CharField(max_length=32, choices=ImportType.choices)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="dataset_batches",
    )
    source_file = models.FileField(
        upload_to="dataset_batches/%Y/%m/%d",
        max_length=255,
    )
    original_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64)
    file_size = models.PositiveBigIntegerField()
    status = models.CharField(
        max_length=32,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    total_rows = models.PositiveIntegerField(default=0)
    valid_rows = models.PositiveIntegerField(default=0)
    invalid_rows = models.PositiveIntegerField(default=0)
    error_summary = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = DatasetBatchQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["import_type", "file_sha256"],
                name="unique_import_type_file_hash",
            )
        ]
        indexes = [
            models.Index(
                fields=["import_type", "created_at"],
                name="dataset_import_created_idx",
            )
        ]

    def __str__(self):
        return f"{self.original_filename} ({self.get_import_type_display()})"


class DatasetError(models.Model):
    batch = models.ForeignKey(
        DatasetBatch,
        on_delete=models.CASCADE,
        related_name="errors",
    )
    row_number = models.PositiveIntegerField()
    field_name = models.CharField(max_length=64, blank=True)
    error_code = models.CharField(max_length=64)
    message = models.CharField(max_length=255)

    class Meta:
        ordering = ["row_number", "id"]
        indexes = [
            models.Index(
                fields=["batch", "row_number"],
                name="dataset_error_row_idx",
            )
        ]


class ProcessRecord(models.Model):
    batch = models.ForeignKey(
        DatasetBatch,
        on_delete=models.PROTECT,
        related_name="process_records",
    )
    enrollment = models.ForeignKey(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="process_records",
    )
    observed_through_week = models.PositiveSmallIntegerField()
    data_updated_at = models.DateTimeField()
    assignment_completion_rate = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    assignment_average_score = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    late_submission_count = models.PositiveIntegerField(null=True, blank=True)
    missing_submission_count = models.PositiveIntegerField(null=True, blank=True)
    quiz_completion_rate = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    quiz_average_score = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    quiz_recent_delta = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    attendance_rate = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    absence_count = models.PositiveIntegerField(null=True, blank=True)
    midterm_score = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    midterm_rank_percentile = models.DecimalField(
        max_digits=6, decimal_places=4, null=True, blank=True
    )
    platform_active_days = models.PositiveIntegerField(null=True, blank=True)
    platform_study_minutes = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    discussion_posts = models.PositiveIntegerField(null=True, blank=True)
    prior_course_average = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True
    )
    prior_failed_courses = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "enrollment"],
                name="unique_process_record_in_batch",
            )
        ]


class HistoricalOutcome(models.Model):
    batch = models.ForeignKey(
        DatasetBatch,
        on_delete=models.PROTECT,
        related_name="historical_outcomes",
    )
    enrollment = models.ForeignKey(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="historical_outcomes",
    )
    final_total_score = models.DecimalField(max_digits=5, decimal_places=2)
    published_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "enrollment"],
                name="unique_historical_outcome_in_batch",
            )
        ]


class FollowUpResult(models.Model):
    batch = models.ForeignKey(
        DatasetBatch,
        on_delete=models.PROTECT,
        related_name="followup_results",
    )
    enrollment = models.ForeignKey(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="followup_results",
    )
    final_total_score = models.DecimalField(max_digits=5, decimal_places=2)
    published_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "enrollment"],
                name="unique_followup_result_in_batch",
            )
        ]
