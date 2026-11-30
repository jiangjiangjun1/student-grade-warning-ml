from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase


class AuditEventTests(TestCase):
    def test_audit_event_is_append_only(self):
        user = get_user_model().objects.create_user(
            username="audit-user",
            password="test-password",
        )
        AuditEvent = apps.get_model("audit_logs", "AuditEvent")
        event = AuditEvent.objects.create(
            actor=user,
            action="EXPORT",
            object_type="WarningReport",
            details={"row_count": 2},
        )

        event.details = {"row_count": 3}
        with self.assertRaises(ValueError):
            event.save()
