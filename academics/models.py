from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Student(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "在读"
        INACTIVE = "INACTIVE", "停用"

    student_no = models.CharField(max_length=32, unique=True)
    display_name = models.CharField(max_length=80)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    def __str__(self):
        return f"{self.student_no} {self.display_name}"


class Term(models.Model):
    code = models.CharField(max_length=32, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    total_weeks = models.PositiveSmallIntegerField(default=16)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__lt=F("end_date")),
                name="term_start_before_end",
            )
        ]

    def __str__(self):
        return self.code


class Course(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=120)
    credits = models.DecimalField(max_digits=4, decimal_places=1)
    course_type = models.CharField(max_length=32)

    def __str__(self):
        return f"{self.code} {self.name}"


class CourseOfferingQuerySet(models.QuerySet):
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
            return self.filter(teacher=user)
        return self.none()


class CourseOffering(models.Model):
    term = models.ForeignKey(Term, on_delete=models.PROTECT, related_name="offerings")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="offerings")
    class_code = models.CharField(max_length=32)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="course_offerings",
    )
    cutoff_week = models.PositiveSmallIntegerField(default=8)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    cutoff_at = models.DateTimeField()

    objects = CourseOfferingQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["term", "course", "class_code"],
                name="unique_offering_business_key",
            ),
            models.CheckConstraint(
                condition=Q(start_at__lt=F("end_at")),
                name="offering_start_before_end",
            ),
            models.CheckConstraint(
                condition=Q(cutoff_week__gte=1),
                name="offering_cutoff_week_positive",
            ),
            models.CheckConstraint(
                condition=Q(cutoff_at__gte=F("start_at"))
                & Q(cutoff_at__lte=F("end_at")),
                name="offering_cutoff_within_dates",
            ),
        ]
        indexes = [
            models.Index(fields=["teacher", "term"], name="offering_teacher_term_idx"),
        ]

    def __str__(self):
        return f"{self.term.code} {self.course.code} {self.class_code}"


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "在修"
        WITHDRAWN = "WITHDRAWN", "退课"

    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    course_offering = models.ForeignKey(
        CourseOffering,
        on_delete=models.PROTECT,
        related_name="enrollments",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course_offering"],
                name="unique_student_offering_enrollment",
            )
        ]
        indexes = [
            models.Index(
                fields=["course_offering", "status"],
                name="enrollment_offering_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.student.student_no} - {self.course_offering}"
