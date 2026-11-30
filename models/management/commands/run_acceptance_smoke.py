import hashlib
import json
import time
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts.models import UserProfile
from data_imports.models import DatasetBatch, FollowUpResult, HistoricalOutcome
from features.models import FeatureSnapshot
from followups.models import EvaluationResult
from followups.services import evaluate_predictions
from models.services import activate_model
from models.synthetic import generate_synthetic_dataset
from models.training import train_and_compare_models
from warning_center.models import PredictionRecord, ThresholdVersion
from warning_center.services import run_batch_prediction


class Command(BaseCommand):
    help = "运行单机 5,000 条记录的导入、训练、预测和回验冒烟验收"

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=901)
        parser.add_argument("--records", type=int, default=5000)
        parser.add_argument("--students", type=int, default=1500)
        parser.add_argument("--offerings", type=int, default=24)
        parser.add_argument("--n-estimators", type=int, default=40)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        seed = options["seed"]
        prefix = f"SYN{seed:03d}"
        if get_user_model().objects.filter(username=f"acceptance-{seed}").exists():
            raise CommandError("该 seed 的验收数据已存在，请使用新的 --seed 或空数据库")

        started = time.perf_counter()
        User = get_user_model()
        admin = User.objects.create_user(
            username=f"acceptance-admin-{seed}",
            password="acceptance-not-for-login",
        )
        UserProfile.objects.create(user=admin, role=UserProfile.Role.ADMIN)
        teacher = User.objects.create_user(
            username=f"acceptance-{seed}",
            password="acceptance-not-for-login",
        )
        UserProfile.objects.create(user=teacher, role=UserProfile.Role.TEACHER)

        dataset_started = time.perf_counter()
        dataset = generate_synthetic_dataset(
            actor=teacher,
            seed=seed,
            student_count=options["students"],
            offering_count=options["offerings"],
            record_count=options["records"],
        )
        dataset_seconds = time.perf_counter() - dataset_started

        training_started = time.perf_counter()
        training = train_and_compare_models(
            actor=admin,
            seed=42,
            n_estimators=options["n_estimators"],
        )
        model = activate_model(training.selected, admin)
        training_seconds = time.perf_counter() - training_started

        threshold, _ = ThresholdVersion.objects.get_or_create(
            version=f"acceptance-{seed}",
            defaults={
                "red_threshold": Decimal("0.70"),
                "yellow_threshold": Decimal("0.45"),
                "blue_threshold": Decimal("0.25"),
                "state": ThresholdVersion.State.ACTIVE,
                "rationale": "5,000 条单机冒烟验收阈值",
            },
        )
        if threshold.state != ThresholdVersion.State.ACTIVE:
            ThresholdVersion.objects.exclude(pk=threshold.pk).filter(
                state=ThresholdVersion.State.ACTIVE
            ).update(state=ThresholdVersion.State.RETIRED)
            threshold.state = ThresholdVersion.State.ACTIVE
            threshold.save(update_fields=["state"])

        prediction_started = time.perf_counter()
        runs = []
        for snapshot in FeatureSnapshot.objects.filter(
            status=FeatureSnapshot.Status.READY,
            course_offering__teacher=teacher,
        ).order_by("pk"):
            runs.append(
                run_batch_prediction(
                    snapshot_id=snapshot.pk,
                    model_version_id=model.pk,
                    threshold_version_id=threshold.pk,
                    actor=teacher,
                    request_key=f"acceptance-{seed}-snapshot-{snapshot.pk}",
                ).run
            )
        prediction_seconds = time.perf_counter() - prediction_started

        first_run = runs[0]
        followup_batch = DatasetBatch.objects.create(
            import_type=DatasetBatch.ImportType.FOLLOW_UP,
            uploaded_by=teacher,
            source_file=f"dataset_batches/acceptance-followup-{seed}.csv",
            original_filename=f"acceptance-followup-{seed}.csv",
            file_sha256=hashlib.sha256(
                f"acceptance-followup-{seed}".encode("utf-8")
            ).hexdigest(),
            file_size=first_run.records.count(),
            status=DatasetBatch.Status.VALIDATED,
        )
        matched_ids = set(
            first_run.records.values_list("enrollment_id", flat=True)
        )
        for outcome in HistoricalOutcome.objects.filter(
            enrollment__course_offering=first_run.snapshot.course_offering
        ):
            if outcome.enrollment_id not in matched_ids:
                continue
            FollowUpResult.objects.create(
                batch=followup_batch,
                enrollment=outcome.enrollment,
                final_total_score=outcome.final_total_score,
                published_at=outcome.published_at + timedelta(days=1),
            )

        followup_started = time.perf_counter()
        evaluation = evaluate_predictions(
            first_run.pk,
            followup_batch.pk,
            teacher,
        ).evaluation
        followup_seconds = time.perf_counter() - followup_started

        risk_counts = Counter(
            PredictionRecord.objects.filter(
                run__snapshot__course_offering__teacher=teacher
            ).values_list("risk_level", flat=True)
        )
        result = {
            "status": "passed",
            "seed": seed,
            "dataset": dataset,
            "counts": {
                "dataset_batches": DatasetBatch.objects.filter(
                    uploaded_by__in=[admin, teacher]
                ).count(),
                "feature_records": sum(
                    FeatureSnapshot.objects.filter(
                        course_offering__teacher=teacher
                    ).values_list("record_count", flat=True)
                ),
                "prediction_runs": len(runs),
                "prediction_records": sum(run.records.count() for run in runs),
                "evaluations": EvaluationResult.objects.filter(
                    prediction_run__snapshot__course_offering__teacher=teacher
                ).count(),
            },
            "risk_counts": dict(risk_counts),
            "active_model": {
                "id": model.pk,
                "algorithm": model.algorithm,
                "metrics": model.metrics,
            },
            "followup_metrics": evaluation.metrics,
            "timings_seconds": {
                "dataset": round(dataset_seconds, 2),
                "training": round(training_seconds, 2),
                "prediction": round(prediction_seconds, 2),
                "followup": round(followup_seconds, 2),
                "total": round(time.perf_counter() - started, 2),
            },
        }
        payload = json.dumps(result, ensure_ascii=False, indent=2)
        if options["output"]:
            options["output"].parent.mkdir(parents=True, exist_ok=True)
            options["output"].write_text(payload + "\n", encoding="utf-8")
        self.stdout.write(payload)
