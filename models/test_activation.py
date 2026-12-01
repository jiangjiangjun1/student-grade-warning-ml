from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ModelActivationTransitionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_user(
            username="activation-admin",
            password="test-password",
        )
        apps.get_model("accounts", "UserProfile").objects.create(
            user=cls.actor,
            role="ADMIN",
        )

    def make_model(self, algorithm):
        ModelVersion = apps.get_model("models", "ModelVersion")
        return ModelVersion.objects.create(
            algorithm=algorithm,
            state="EVALUATED",
            artifact=f"model_artifacts/{algorithm.lower()}.joblib",
            dataset_version="test",
            data_fingerprint="1" * 64,
            split_fingerprint="2" * 64,
            feature_schema_version="v1",
            metrics={
                "validation": {"recall": 0.7},
                "test": {"recall": 0.8},
            },
            created_by=self.actor,
        )

    def test_retired_model_can_be_activated_again(self):
        from models.services import activate_model

        xgboost = self.make_model("XGBOOST")
        random_forest = self.make_model("RANDOM_FOREST")

        activate_model(xgboost, self.actor)
        activate_model(random_forest, self.actor)
        reactivated = activate_model(xgboost, self.actor)

        self.assertEqual(reactivated.state, "ACTIVE")
        self.assertTrue(reactivated.is_selected)
        random_forest.refresh_from_db()
        self.assertEqual(random_forest.state, "RETIRED")
        self.assertFalse(random_forest.is_selected)
        ModelVersion = apps.get_model("models", "ModelVersion")
        self.assertEqual(
            ModelVersion.objects.filter(state="ACTIVE").count(),
            1,
        )
        self.assertEqual(
            ModelVersion.objects.filter(is_selected=True).count(),
            1,
        )
        audit_count = apps.get_model("audit_logs", "AuditEvent").objects.filter(
            action="MODEL_ACTIVATED"
        ).count()
        self.assertEqual(audit_count, 3)

    def test_model_center_offers_retired_model_reactivation(self):
        from models.services import activate_model

        xgboost = self.make_model("XGBOOST")
        random_forest = self.make_model("RANDOM_FOREST")
        activate_model(xgboost, self.actor)
        activate_model(random_forest, self.actor)
        self.client.force_login(self.actor)

        page = self.client.get(reverse("model-center"))
        response = self.client.post(
            reverse("model-center"),
            {"model_id": xgboost.pk},
        )

        self.assertContains(page, "重新启用")
        self.assertRedirects(response, reverse("model-center"))
        xgboost.refresh_from_db()
        self.assertEqual(xgboost.state, "ACTIVE")
