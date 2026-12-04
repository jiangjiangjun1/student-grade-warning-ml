from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ReportScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="report-admin",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.admin,
            role="ADMIN",
        )
        cls.teacher_a = User.objects.create_user(
            username="teacher-a",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.teacher_a,
            role="TEACHER",
        )
        cls.teacher_b = User.objects.create_user(
            username="teacher-b",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.teacher_b,
            role="TEACHER",
        )

        Term = apps.get_model("academics", "Term")
        Course = apps.get_model("academics", "Course")
        CourseOffering = apps.get_model("academics", "CourseOffering")
        Student = apps.get_model("academics", "Student")
        Enrollment = apps.get_model("academics", "Enrollment")
        DatasetBatch = apps.get_model("data_imports", "DatasetBatch")
        FeatureSnapshot = apps.get_model("features", "FeatureSnapshot")
        FeatureRecord = apps.get_model("features", "FeatureRecord")
        ModelVersion = apps.get_model("models", "ModelVersion")
        ThresholdVersion = apps.get_model("warnings", "ThresholdVersion")
        PredictionRun = apps.get_model("warnings", "PredictionRun")
        PredictionRecord = apps.get_model("warnings", "PredictionRecord")

        term = Term.objects.create(
            code="2026-AUTUMN",
            start_date=date(2026, 9, 1),
            end_date=date(2026, 12, 20),
            total_weeks=16,
        )
        course = Course.objects.create(
            code="CS101",
            name="程序设计基础",
            credits=4,
            course_type="专业必修",
        )
        model = ModelVersion.objects.create(
            algorithm="LOGISTIC_REGRESSION",
            state="ACTIVE",
            artifact="model_artifacts/report.joblib",
            dataset_version="test",
            data_fingerprint="3" * 64,
            split_fingerprint="4" * 64,
            feature_schema_version="v1",
            metrics={"test": {"recall": 0.8}},
            created_by=cls.admin,
        )
        threshold = ThresholdVersion.objects.create(
            version="v1",
            red_threshold=Decimal("0.70"),
            yellow_threshold=Decimal("0.45"),
            blue_threshold=Decimal("0.25"),
            state="ACTIVE",
        )
        tz = ZoneInfo("Asia/Shanghai")
        for index, teacher in enumerate((cls.teacher_a, cls.teacher_b), start=1):
            offering = CourseOffering.objects.create(
                term=term,
                course=course,
                class_code=f"R{index}",
                teacher=teacher,
                cutoff_week=8,
                start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
                end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
                cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
            )
            student = Student.objects.create(
                student_no=f"S{index:04d}",
                display_name=f"学生{index}",
            )
            enrollment = Enrollment.objects.create(
                student=student,
                course_offering=offering,
            )
            batch = DatasetBatch.objects.create(
                import_type="PROCESS",
                uploaded_by=teacher,
                source_file=f"dataset_batches/report-{index}.csv",
                original_filename=f"report-{index}.csv",
                file_sha256=str(index) * 64,
                file_size=1,
                status="FEATURE_READY",
            )
            snapshot = FeatureSnapshot.objects.create(
                batch=batch,
                course_offering=offering,
                cutoff_at=offering.cutoff_at,
                schema_version="v1",
                feature_names=[],
                status="READY",
                record_count=1,
                created_by=teacher,
            )
            feature_record = FeatureRecord.objects.create(
                snapshot=snapshot,
                enrollment=enrollment,
                features={},
                completeness=Decimal("1.0000"),
            )
            run = PredictionRun.objects.create(
                snapshot=snapshot,
                model_version=model,
                threshold_version=threshold,
                request_key=f"report-run-{index}",
                status="SUCCEEDED",
                created_by=teacher,
            )
            PredictionRecord.objects.create(
                run=run,
                feature_record=feature_record,
                enrollment=enrollment,
                model_version=model,
                threshold_version=threshold,
                probability=Decimal("0.8000"),
                risk_level="RED",
                top_factors=[],
            )

    def test_anonymous_report_access_redirects_to_login(self):
        response = self.client.get(reverse("report-dashboard"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('report-dashboard')}",
        )

    def test_teacher_export_only_contains_own_scope(self):
        self.client.force_login(self.teacher_a)

        response = self.client.get(reverse("report-warning-export"))

        body = response.content.decode("utf-8")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))
        self.assertIn("学号", body)
        self.assertIn("风险等级", body)
        self.assertIn("2026-2027学年第一学期", body)
        self.assertIn("高风险", body)
        self.assertNotIn("student_no", body)
        self.assertIn("S0001", body)
        self.assertNotIn("S0002", body)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get()
        self.assertEqual(audit.action, "EXPORT")
        self.assertEqual(audit.actor, self.teacher_a)
        self.assertEqual(audit.details["row_count"], 1)

    def test_admin_export_contains_full_scope(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("report-warning-export"))
        body = response.content.decode("utf-8")

        self.assertIn("S0001", body)
        self.assertIn("S0002", body)

    def test_report_excludes_non_warning_predictions(self):
        PredictionRecord = apps.get_model("warnings", "PredictionRecord")
        PredictionRecord.objects.filter(
            enrollment__course_offering__teacher=self.teacher_a
        ).update(risk_level="NONE")
        self.client.force_login(self.teacher_a)

        response = self.client.get(reverse("report-dashboard"))
        export = self.client.get(reverse("report-warning-export"))

        self.assertEqual(response.context["warning_count"], 0)
        self.assertNotIn("S0001", export.content.decode("utf-8"))

    def test_export_neutralizes_spreadsheet_formulas(self):
        Student = apps.get_model("academics", "Student")
        Student.objects.filter(student_no="S0001").update(student_no="=1+1")
        self.client.force_login(self.teacher_a)

        response = self.client.get(reverse("report-warning-export"))

        self.assertIn("'=1+1", response.content.decode("utf-8"))
