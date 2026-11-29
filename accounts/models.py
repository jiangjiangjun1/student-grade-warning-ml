from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    class Role(models.TextChoices):
        TEACHER = "TEACHER", "教师"
        ADMIN = "ADMIN", "教务管理者"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        max_length=16,
        choices=Role.choices,
        default=Role.TEACHER,
    )

    def __str__(self):
        return f"{self.user.get_username()} ({self.get_role_display()})"
