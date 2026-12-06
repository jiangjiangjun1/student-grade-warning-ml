import shutil
import tempfile
from decimal import Decimal

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


class PredictionWorkflowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media_root = tempfile.mkdtemp(prefix="grade-warning-tests-")
        cls.media_override = override_settings(MEDIA_ROOT=cls.media_root)
        cls.media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.media_override.disable()
        shutil.rmtree(cls.media_root, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        from models.synthetic import generate_synthetic_dataset
        from models.training import train_and_compare_models

        User = get_user_model()
        cls.admin = User.objects.create_user(
            username="warning-admin",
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
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.teacher_b,
            role="TEACHER",
        )
        generate_synthetic_dataset(
            actor=cls.admin,
            seed=51,
            student_count=60,
            offering_count=6,
            record_count=180,
        )
        training = train_and_compare_models(
            actor=cls.admin,
            seed=42,
            n_estimators=20,
        )
        from models.services import activate_model

        cls.model = activate_model(training.selected, cls.admin)
        ThresholdVersion = apps.get_model("warnings", "ThresholdVersion")
        cls.threshold = ThresholdVersion.objects.create(
            version="v1",
            red_threshold=Decimal("0.70"),
            yellow_threshold=Decimal("0.45"),
            blue_threshold=Decimal("0.25"),
            state="ACTIVE",
            rationale="测试默认阈值",
        )
        cls.snapshot_a, cls.snapshot_b = list(
            apps.get_model("features", "FeatureSnapshot")
            .objects.filter(status="READY")
            .order_by("pk")[:2]
        )
        cls.snapshot_a.course_offering.teacher = cls.teacher_a
        cls.snapshot_a.course_offering.save(update_fields=["teacher"])
        cls.snapshot_b.course_offering.teacher = cls.teacher_b
        cls.snapshot_b.course_offering.save(update_fields=["teacher"])

    def run_prediction(
        self,
        snapshot=None,
        actor=None,
        request_key="prediction-request-1",
    ):
        from warning_center.services import run_batch_prediction

        return run_batch_prediction(
            snapshot_id=(snapshot or self.snapshot_a).pk,
            model_version_id=self.model.pk,
            threshold_version_id=self.threshold.pk,
            actor=actor or self.teacher_a,
            request_key=request_key,
        )

    def test_threshold_boundaries_map_to_expected_risk_levels(self):
        from warning_center.services import risk_level_for_probability

        cases = (
            (Decimal("0.70"), "RED"),
            (Decimal("0.6999"), "YELLOW"),
            (Decimal("0.45"), "YELLOW"),
            (Decimal("0.4499"), "BLUE"),
            (Decimal("0.25"), "BLUE"),
            (Decimal("0.2499"), "NONE"),
        )

        for probability, expected in cases:
            with self.subTest(probability=probability):
                self.assertEqual(
                    risk_level_for_probability(probability, self.threshold),
                    expected,
                )

    def test_run_creates_immutable_predictions_with_top_factors(self):
        result = self.run_prediction()

        self.assertTrue(result.created)
        self.assertEqual(result.run.status, "SUCCEEDED")
        self.assertEqual(
            result.run.records.count(),
            self.snapshot_a.record_count,
        )
        record = result.run.records.first()
        self.assertIsNotNone(record.probability)
        self.assertIn(
            record.risk_level,
            {"RED", "YELLOW", "BLUE", "NONE"},
        )
        self.assertEqual(len(record.top_factors), 3)
        self.assertEqual(record.model_version_id, self.model.pk)
        self.assertEqual(record.threshold_version_id, self.threshold.pk)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get(
            action="PREDICTION"
        )
        self.assertEqual(audit.action, "PREDICTION")
        self.assertEqual(audit.object_id, str(result.run.pk))
        record.probability = Decimal("0.99")
        with self.assertRaises(ValueError):
            record.save()

    def test_repeated_request_key_returns_existing_run(self):
        first = self.run_prediction(request_key="same-request")
        second = self.run_prediction(request_key="same-request")

        self.assertTrue(first.created)
        self.assertFalse(second.created)
        self.assertEqual(first.run.pk, second.run.pk)
        self.assertEqual(
            apps.get_model("warnings", "PredictionRun").objects.count(),
            1,
        )

    def test_insufficient_record_has_no_probability_or_factors(self):
        feature_record = self.snapshot_a.records.order_by("pk").first()
        apps.get_model("features", "FeatureRecord").objects.filter(
            pk=feature_record.pk
        ).update(is_insufficient=True)

        run = self.run_prediction().run

        prediction = run.records.get(feature_record=feature_record)
        self.assertEqual(prediction.risk_level, "INSUFFICIENT")
        self.assertIsNone(prediction.probability)
        self.assertEqual(prediction.top_factors, [])

    def test_teacher_cannot_predict_another_teachers_offering(self):
        from warning_center.services import PredictionAccessDenied

        with self.assertRaises(PredictionAccessDenied):
            self.run_prediction(actor=self.teacher_b)

    def test_non_active_model_cannot_be_used(self):
        from warning_center.services import PredictionSourceInvalid

        inactive = apps.get_model("models", "ModelVersion").objects.filter(
            is_selected=False
        ).first()
        self.assertIsNotNone(inactive)
        self.assertNotEqual(inactive.state, "ACTIVE")

        with self.assertRaises(PredictionSourceInvalid):
            self.run_prediction_with_model(inactive)

    def run_prediction_with_model(self, model):
        from warning_center.services import run_batch_prediction

        return run_batch_prediction(
            snapshot_id=self.snapshot_a.pk,
            model_version_id=model.pk,
            threshold_version_id=self.threshold.pk,
            actor=self.teacher_a,
            request_key="active-model-check",
        )

    def test_warning_list_and_detail_enforce_teacher_scope(self):
        own = self.run_prediction(
            snapshot=self.snapshot_a,
            actor=self.teacher_a,
            request_key="teacher-a-request",
        ).run
        other = self.run_prediction(
            snapshot=self.snapshot_b,
            actor=self.teacher_b,
            request_key="teacher-b-request",
        ).run
        self.client.force_login(self.teacher_a)

        own_record = own.records.exclude(risk_level="NONE").first()
        other_record = other.records.exclude(risk_level="NONE").first()
        self.assertIsNotNone(own_record)
        self.assertIsNotNone(other_record)
        response = self.client.get(
            reverse("warning-list"),
            {"q": own_record.enrollment.student.student_no},
        )
        self.assertContains(response, f"#{own_record.pk}")
        self.assertNotContains(response, f"#{other_record.pk}")
        denied = self.client.get(
            reverse("warning-detail", args=[other_record.pk])
        )
        self.assertEqual(denied.status_code, 404)

    def test_warning_list_paginates_visible_scope(self):
        self.run_prediction(
            snapshot=self.snapshot_a,
            actor=self.teacher_a,
            request_key="teacher-page-request",
        )
        self.client.force_login(self.teacher_a)

        response = self.client.get(reverse("warning-list"))

        page_obj = response.context["page_obj"]
        visible_count = (
            apps.get_model("warnings", "PredictionRecord")
            .objects.visible_to(self.teacher_a)
            .exclude(risk_level="NONE")
            .count()
        )
        self.assertEqual(page_obj.paginator.count, visible_count)
        self.assertLessEqual(len(page_obj.object_list), 20)
        if page_obj.paginator.num_pages > 1:
            second_page = self.client.get(reverse("warning-list"), {"page": 2})
            self.assertEqual(second_page.context["page_obj"].number, 2)

    def test_warning_detail_shows_intervention_and_history(self):
        from interventions.services import acknowledge_warning

        run = self.run_prediction(
            snapshot=self.snapshot_a,
            actor=self.teacher_a,
            request_key="warning-intervention-detail",
        ).run
        warning = run.records.exclude(risk_level="NONE").first()
        self.assertIsNotNone(warning)
        case = acknowledge_warning(warning.pk, self.teacher_a).case
        self.client.force_login(self.teacher_a)

        response = self.client.get(
            reverse("warning-detail", args=[warning.pk])
        )

        self.assertContains(response, "干预案例")
        self.assertContains(response, "已确认预警")
        self.assertContains(
            response,
            reverse("intervention-detail", args=[case.pk]),
        )

    def test_prediction_run_list_displays_creator_name(self):
        self.run_prediction(
            snapshot=self.snapshot_a,
            actor=self.teacher_a,
            request_key="creator-name-check",
        )
        self.client.force_login(self.teacher_a)

        response = self.client.get(reverse("prediction-run-list"))

        self.assertContains(response, "王老师")
        self.assertNotContains(response, "teacher-a")

    def test_warning_list_filters_and_displays_both_batch_sources(self):
        run = self.run_prediction(
            snapshot=self.snapshot_a,
            actor=self.teacher_a,
            request_key="batch-source-filter",
        ).run
        self.client.force_login(self.teacher_a)

        response = self.client.get(
            reverse("warning-list"),
            {
                "process_batch": run.snapshot.batch_id,
                "prediction_run": run.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"#{run.snapshot.batch_id}")
        self.assertContains(response, run.snapshot.batch.original_filename)
        self.assertContains(response, f"#{run.pk}")
        self.assertContains(response, run.request_key)
