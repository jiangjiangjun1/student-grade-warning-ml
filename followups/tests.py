from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase


class EvaluationWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="followup-admin",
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
        FollowUpResult = apps.get_model("data_imports", "FollowUpResult")
        FeatureSnapshot = apps.get_model("features", "FeatureSnapshot")
        FeatureRecord = apps.get_model("features", "FeatureRecord")
        ModelVersion = apps.get_model("models", "ModelVersion")
        ThresholdVersion = apps.get_model("warnings", "ThresholdVersion")
        PredictionRun = apps.get_model("warnings", "PredictionRun")
        PredictionRecord = apps.get_model("warnings", "PredictionRecord")
        InterventionCase = apps.get_model("interventions", "InterventionCase")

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
        batch = DatasetBatch.objects.create(
            import_type="PROCESS",
            uploaded_by=cls.teacher_a,
            source_file="dataset_batches/followup.csv",
            original_filename="followup.csv",
            file_sha256="e" * 64,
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
            record_count=5,
            created_by=cls.teacher_a,
        )
        model = ModelVersion.objects.create(
            algorithm="LOGISTIC_REGRESSION",
            state="ACTIVE",
            artifact="model_artifacts/followup.joblib",
            dataset_version="test",
            data_fingerprint="1" * 64,
            split_fingerprint="2" * 64,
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
            request_key="followup-run",
            status="SUCCEEDED",
            created_by=cls.teacher_a,
        )
        enrollment_rows = []
        for index, (probability, final_score, insufficient) in enumerate(
            (
                ("0.80", 55, False),
                ("0.60", 75, False),
                ("0.40", 58, False),
                ("0.30", 82, False),
                ("0.90", 52, True),
            ),
            start=1,
        ):
            student = Student.objects.create(
                student_no=f"S{index:04d}",
                display_name=f"学生{index}",
            )
            enrollment = Enrollment.objects.create(
                student=student,
                course_offering=offering,
            )
            feature_record = FeatureRecord.objects.create(
                snapshot=snapshot,
                enrollment=enrollment,
                features={},
                completeness=Decimal("1.0000"),
                is_insufficient=insufficient,
            )
            prediction = PredictionRecord.objects.create(
                run=run,
                feature_record=feature_record,
                enrollment=enrollment,
                model_version=model,
                threshold_version=threshold,
                probability=Decimal(probability),
                risk_level=(
                    "INSUFFICIENT"
                    if insufficient
                    else "RED" if Decimal(probability) >= Decimal("0.70")
                    else "YELLOW" if Decimal(probability) >= Decimal("0.45")
                    else "BLUE"
                ),
                top_factors=[],
            )
            enrollment_rows.append((enrollment, final_score, prediction))

        followup_batch = DatasetBatch.objects.create(
            import_type="FOLLOW_UP",
            uploaded_by=cls.teacher_a,
            source_file="dataset_batches/followup-results.csv",
            original_filename="followup-results.csv",
            file_sha256="f" * 64,
            file_size=1,
            status="VALIDATED",
        )
        for enrollment, final_score, _ in enrollment_rows:
            FollowUpResult.objects.create(
                batch=followup_batch,
                enrollment=enrollment,
                final_total_score=final_score,
                published_at=datetime(2026, 12, 21, 9, 0, tzinfo=tz),
            )
        cls.prediction_run = run
        cls.followup_batch = followup_batch
        cls.completed_case = InterventionCase.objects.create(
            prediction=enrollment_rows[0][2],
            owner=cls.teacher_a,
            created_by=cls.teacher_a,
            status="COMPLETED",
            measure_summary="完成辅导",
        )

    def evaluate(self, actor=None):
        from followups.services import evaluate_predictions

        return evaluate_predictions(
            self.prediction_run.pk,
            self.followup_batch.pk,
            actor or self.teacher_a,
        )

    def test_evaluation_calculates_fixed_metrics_and_excludes_insufficient(self):
        result = self.evaluate()
        metrics = result.evaluation.metrics

        self.assertTrue(result.created)
        self.assertEqual(metrics["confusion_matrix"]["tp"], 1)
        self.assertEqual(metrics["confusion_matrix"]["fp"], 1)
        self.assertEqual(metrics["confusion_matrix"]["fn"], 1)
        self.assertEqual(metrics["confusion_matrix"]["tn"], 1)
        self.assertEqual(metrics["accuracy"], 0.5)
        self.assertEqual(metrics["recall"], 0.5)
        self.assertEqual(metrics["false_positive_rate"], 0.5)
        self.assertEqual(metrics["precision"], 0.5)
        self.assertEqual(metrics["f1"], 0.5)
        self.assertEqual(metrics["brier_score"], 0.2125)
        self.assertEqual(result.evaluation.matched_count, 4)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get()
        self.assertEqual(audit.action, "FOLLOWUP")
        self.assertEqual(audit.object_id, str(result.evaluation.pk))

    def test_evaluation_is_idempotent(self):
        first = self.evaluate()
        second = self.evaluate()

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.evaluation.pk, second.evaluation.pk)
        self.assertEqual(
            apps.get_model("followups", "EvaluationResult").objects.count(),
            1,
        )

    def test_evaluation_does_not_change_predictions_and_marks_followed_up(self):
        original = list(
            self.prediction_run.records.order_by("pk").values_list(
                "probability", "risk_level"
            )
        )

        self.evaluate()

        self.assertEqual(
            list(
                self.prediction_run.records.order_by("pk").values_list(
                    "probability", "risk_level"
                )
            ),
            original,
        )
        self.completed_case.refresh_from_db()
        self.assertEqual(self.completed_case.status, "FOLLOWED_UP")
        self.assertEqual(self.completed_case.updates.last().to_status, "FOLLOWED_UP")

    def test_teacher_cannot_evaluate_another_teachers_run(self):
        from followups.services import FollowupAccessDenied

        with self.assertRaises(FollowupAccessDenied):
            self.evaluate(actor=self.teacher_b)

    def test_invalid_followup_batch_type_is_rejected(self):
        from followups.services import FollowupSourceInvalid

        self.followup_batch.import_type = "PROCESS"
        self.followup_batch.save(update_fields=["import_type"])
        with self.assertRaises(FollowupSourceInvalid):
            self.evaluate()
