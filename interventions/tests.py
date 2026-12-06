from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class InterventionWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="intervention-admin",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.admin,
            role="ADMIN",
        )
        cls.teacher_a = User.objects.create_user(
            username="teacher-a",
            password="test-password",
            first_name="王",
            last_name="老师",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.teacher_a,
            role="TEACHER",
        )
        cls.teacher_b = User.objects.create_user(
            username="teacher-b",
            password="test-password",
            first_name="李",
            last_name="老师",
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
            code="2026-fall",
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
        tz = ZoneInfo("Asia/Shanghai")
        offering = CourseOffering.objects.create(
            term=term,
            course=course,
            class_code="A",
            teacher=cls.teacher_a,
            cutoff_week=8,
            start_at=datetime(2026, 9, 1, 8, 0, tzinfo=tz),
            end_at=datetime(2026, 12, 20, 18, 0, tzinfo=tz),
            cutoff_at=datetime(2026, 10, 26, 23, 59, tzinfo=tz),
        )
        student = Student.objects.create(
            student_no="S0001",
            display_name="测试学生",
        )
        enrollment = Enrollment.objects.create(
            student=student,
            course_offering=offering,
        )
        batch = DatasetBatch.objects.create(
            import_type="PROCESS",
            uploaded_by=cls.admin,
            source_file="dataset_batches/intervention.csv",
            original_filename="intervention.csv",
            file_sha256="b" * 64,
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
            created_by=cls.admin,
        )
        feature_record = FeatureRecord.objects.create(
            snapshot=snapshot,
            enrollment=enrollment,
            features={},
            completeness=Decimal("1.0000"),
        )
        model = ModelVersion.objects.create(
            algorithm="LOGISTIC_REGRESSION",
            state="ACTIVE",
            artifact="model_artifacts/test.joblib",
            dataset_version="test",
            data_fingerprint="c" * 64,
            split_fingerprint="d" * 64,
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
        run = PredictionRun.objects.create(
            snapshot=snapshot,
            model_version=model,
            threshold_version=threshold,
            request_key="intervention-fixture",
            status="SUCCEEDED",
            created_by=cls.teacher_a,
        )
        cls.prediction = PredictionRecord.objects.create(
            run=run,
            feature_record=feature_record,
            enrollment=enrollment,
            model_version=model,
            threshold_version=threshold,
            probability=Decimal("0.8200"),
            risk_level="RED",
            top_factors=[],
        )

    def acknowledge(self, actor=None):
        from interventions.services import acknowledge_warning

        return acknowledge_warning(
            self.prediction.pk,
            actor or self.teacher_a,
        )

    def test_acknowledge_warning_creates_pending_case_and_update(self):
        result = self.acknowledge()

        self.assertTrue(result.created)
        self.assertEqual(result.case.status, "PENDING")
        self.assertEqual(result.case.owner, self.teacher_a)
        self.assertEqual(result.case.updates.count(), 1)
        self.assertEqual(result.case.updates.get().action, "CREATED")
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get()
        self.assertEqual(audit.action, "INTERVENTION")
        self.assertEqual(audit.details["action"], "CREATED")

    def test_valid_transitions_append_history(self):
        from interventions.services import record_intervention

        case = self.acknowledge().case
        record_intervention(
            case.pk,
            self.teacher_a,
            target_status="IN_PROGRESS",
            measure_summary="安排课后辅导",
            planned_review_date=date(2026, 11, 10),
            progress="已联系学生",
        )
        result = record_intervention(
            case.pk,
            self.teacher_a,
            target_status="COMPLETED",
            measure_summary="完成两次辅导",
            progress="已完成",
        )

        self.assertEqual(result.case.status, "COMPLETED")
        self.assertEqual(result.case.updates.count(), 3)
        statuses = list(
            result.case.updates.values_list("to_status", flat=True)
        )
        self.assertEqual(statuses, ["PENDING", "IN_PROGRESS", "COMPLETED"])

    def test_invalid_transition_is_rejected(self):
        from interventions.services import (
            InvalidInterventionTransition,
            record_intervention,
        )

        case = self.acknowledge().case

        with self.assertRaises(InvalidInterventionTransition):
            record_intervention(
                case.pk,
                self.teacher_a,
                target_status="COMPLETED",
                measure_summary="跳过进行中",
            )

    def test_cancel_requires_reason(self):
        from interventions.services import (
            InterventionValidationError,
            record_intervention,
        )

        case = self.acknowledge().case
        with self.assertRaises(InterventionValidationError):
            record_intervention(
                case.pk,
                self.teacher_a,
                target_status="CANCELLED",
            )
        result = record_intervention(
            case.pk,
            self.teacher_a,
            target_status="CANCELLED",
            reason="学生已主动退课",
        )
        self.assertEqual(result.case.status, "CANCELLED")
        self.assertEqual(result.case.cancel_reason, "学生已主动退课")

    def test_teacher_cannot_manage_another_teachers_case(self):
        from interventions.services import (
            InterventionAccessDenied,
            record_intervention,
        )

        case = self.acknowledge().case
        with self.assertRaises(InterventionAccessDenied):
            record_intervention(
                case.pk,
                self.teacher_b,
                target_status="IN_PROGRESS",
                measure_summary="越权操作",
            )

    def test_admin_can_reassign_with_reason(self):
        from interventions.services import (
            InterventionAccessDenied,
            reassign_intervention_case,
        )

        case = self.acknowledge().case
        with self.assertRaises(InterventionAccessDenied):
            reassign_intervention_case(
                case.pk,
                self.teacher_a,
                self.teacher_b,
                "教师 A 不能重分派",
            )
        result = reassign_intervention_case(
            case.pk,
            self.admin,
            self.teacher_b,
            "教师 B 接手该课程干预",
        )

        self.assertEqual(result.case.owner, self.teacher_b)
        self.assertEqual(result.case.updates.last().action, "REASSIGNED")

    def test_intervention_pages_enforce_teacher_scope(self):
        case = self.acknowledge().case
        self.client.force_login(self.teacher_a)

        listing = self.client.get(reverse("intervention-list"))
        detail = self.client.get(reverse("intervention-detail", args=[case.pk]))
        self.client.force_login(self.teacher_b)
        denied = self.client.get(reverse("intervention-detail", args=[case.pk]))

        self.assertContains(listing, f"#{case.pk}")
        self.assertContains(listing, "王老师")
        self.assertNotContains(listing, "teacher-a")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(denied.status_code, 404)

    def test_intervention_list_filters_by_status(self):
        from interventions.services import record_intervention

        case = self.acknowledge().case
        record_intervention(
            case.pk,
            self.teacher_a,
            target_status="IN_PROGRESS",
            measure_summary="安排课后辅导",
        )
        self.client.force_login(self.teacher_a)

        pending = self.client.get(
            reverse("intervention-list"),
            {"status": "PENDING"},
        )
        in_progress = self.client.get(
            reverse("intervention-list"),
            {"status": "IN_PROGRESS"},
        )

        self.assertNotContains(pending, f"#{case.pk}")
        self.assertContains(in_progress, f"#{case.pk}")

    def test_in_progress_detail_shows_only_allowed_next_actions(self):
        from interventions.services import record_intervention

        case = self.acknowledge().case
        record_intervention(
            case.pk,
            self.teacher_a,
            target_status="IN_PROGRESS",
            measure_summary="安排课后辅导",
        )
        self.client.force_login(self.teacher_a)

        response = self.client.get(
            reverse("intervention-detail", args=[case.pk])
        )

        self.assertContains(response, "完成干预")
        self.assertContains(response, "取消干预")
        self.assertNotContains(response, "开始干预")
        self.assertContains(response, "已完成干预需要由期末回验自动推进")
