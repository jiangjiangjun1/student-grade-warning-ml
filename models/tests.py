import shutil
import tempfile

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


class MachineLearningTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media_root = tempfile.mkdtemp(prefix="grade-model-tests-")
        cls.media_override = override_settings(MEDIA_ROOT=cls.media_root)
        cls.media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.media_override.disable()
        shutil.rmtree(cls.media_root, ignore_errors=True)

    def make_actor(self):
        user = get_user_model().objects.create_user(
            username="admin-a",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=user,
            role="ADMIN",
        )
        return user


class SyntheticDataTests(MachineLearningTestCase):
    def test_dataframe_is_deterministic_for_same_seed(self):
        from models.synthetic import generate_synthetic_dataframe

        first = generate_synthetic_dataframe(
            seed=17,
            student_count=60,
            offering_count=6,
            record_count=120,
        )
        second = generate_synthetic_dataframe(
            seed=17,
            student_count=60,
            offering_count=6,
            record_count=120,
        )

        self.assertTrue(first.equals(second))
        self.assertEqual(len(first), 120)
        self.assertEqual(first["label"].nunique(), 2)
        self.assertFalse(
            first.duplicated(["student_no", "offering_key"]).any()
        )
        self.assertFalse(first["student_no"].str.contains("SYN").any())
        self.assertTrue(
            first["student_no"].str.fullmatch(r"\d{10}").all()
        )
        self.assertEqual(
            set(first["term_code"]),
            {"2025-AUTUMN", "2026-SPRING", "2026-AUTUMN"},
        )

    def test_database_generator_creates_snapshots_features_and_labels(self):
        from models.synthetic import generate_synthetic_dataset

        actor = self.make_actor()

        summary = generate_synthetic_dataset(
            actor=actor,
            seed=23,
            student_count=60,
            offering_count=6,
            record_count=120,
        )

        self.assertEqual(summary["students"], 60)
        self.assertEqual(summary["offerings"], 6)
        self.assertEqual(summary["records"], 120)
        self.assertEqual(
            apps.get_model("academics", "Enrollment").objects.count(),
            120,
        )
        self.assertEqual(
            apps.get_model("features", "FeatureRecord").objects.count(),
            120,
        )
        self.assertEqual(
            apps.get_model("data_imports", "HistoricalOutcome").objects.count(),
            120,
        )
        Student = apps.get_model("academics", "Student")
        Course = apps.get_model("academics", "Course")
        self.assertFalse(
            Student.objects.filter(display_name__contains="模拟").exists()
        )
        self.assertTrue(
            Course.objects.filter(
                name__in=["程序设计基础", "数据结构与算法"]
            ).exists()
        )

    def test_demo_reset_requires_explicit_confirmation(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo_data", "--reset", verbosity=0)

    def test_generated_batches_store_real_row_counts(self):
        from models.synthetic import generate_synthetic_dataset

        generate_synthetic_dataset(
            actor=self.make_actor(),
            seed=27,
            student_count=60,
            offering_count=6,
            record_count=120,
        )

        DatasetBatch = apps.get_model("data_imports", "DatasetBatch")
        process_batches = DatasetBatch.objects.filter(
            import_type="PROCESS"
        )
        outcome_batch = DatasetBatch.objects.get(
            import_type="HISTORICAL_OUTCOME"
        )
        self.assertEqual(
            sum(process_batches.values_list("total_rows", flat=True)),
            120,
        )
        self.assertEqual(
            sum(process_batches.values_list("valid_rows", flat=True)),
            120,
        )
        self.assertFalse(
            process_batches.exclude(invalid_rows=0).exists()
        )
        self.assertEqual(outcome_batch.total_rows, 120)
        self.assertEqual(outcome_batch.valid_rows, 120)
        self.assertEqual(outcome_batch.invalid_rows, 0)


class ModelTrainingTests(MachineLearningTestCase):
    @classmethod
    def setUpTestData(cls):
        from models.synthetic import generate_synthetic_dataset

        actor = get_user_model().objects.create_user(
            username="training-admin",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=actor,
            role="ADMIN",
        )
        cls.actor = actor
        cls.dataset_summary = generate_synthetic_dataset(
            actor=actor,
            seed=31,
            student_count=60,
            offering_count=6,
            record_count=180,
        )

    def test_training_compares_three_models_and_persists_artifacts(self):
        from models.services import activate_model
        from models.training import explain_model_prediction, train_and_compare_models

        result = train_and_compare_models(
            actor=self.actor,
            seed=42,
            n_estimators=30,
        )

        self.assertEqual(len(result.candidates), 3)
        self.assertEqual(
            {version.algorithm for version in result.candidates},
            {"LOGISTIC_REGRESSION", "RANDOM_FOREST", "XGBOOST"},
        )
        self.assertTrue(all(version.state == "EVALUATED" for version in result.candidates))
        self.assertTrue(all(version.artifact for version in result.candidates))
        self.assertTrue(result.selected.is_selected)
        self.assertIsNotNone(result.selected.metrics["test"])
        self.assertEqual(
            sum(version.is_selected for version in result.candidates),
            1,
        )
        sample = result.split.test.iloc[0].to_dict()
        for version in result.candidates:
            factors = explain_model_prediction(version, sample)
            self.assertEqual(len(factors), 3)
            self.assertTrue(all("feature" in factor for factor in factors))
        activate_model(result.selected, self.actor)
        audit = apps.get_model("audit_logs", "AuditEvent").objects.get()
        self.assertEqual(audit.action, "MODEL_ACTIVATED")
        self.assertEqual(audit.object_id, str(result.selected.pk))

    def test_split_uses_latest_term_and_disjoint_student_groups(self):
        from models.training import load_training_dataset, split_training_dataset

        dataset = load_training_dataset()
        split = split_training_dataset(dataset, seed=42)
        latest_term = dataset["term_code"].iloc[
            dataset["term_start_date"].argmax()
        ]

        self.assertEqual(set(split.test["term_code"]), {latest_term})
        self.assertTrue(
            set(split.train["student_no"]).isdisjoint(split.test["student_no"])
        )
        self.assertTrue(
            set(split.validation["student_no"]).isdisjoint(split.test["student_no"])
        )
        self.assertTrue(
            set(split.train["student_no"]).isdisjoint(
                split.validation["student_no"]
            )
        )
