import hashlib
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import UserProfile
from academics.models import (
    Course,
    CourseOffering,
    Enrollment,
    Student,
    Term,
)
from audit_logs.models import AuditEvent
from data_imports.models import (
    DatasetBatch,
    DatasetError,
    FollowUpResult,
    HistoricalOutcome,
    ProcessRecord,
)
from features.models import FeatureRecord, FeatureSnapshot
from followups.models import EvaluationResult
from followups.services import evaluate_predictions
from interventions.models import InterventionCase, InterventionUpdate
from interventions.services import acknowledge_warning, record_intervention
from models.models import ModelVersion
from models.synthetic import generate_synthetic_dataset
from models.training import train_and_compare_models
from models.services import activate_model
from warning_center.models import (
    PredictionRecord,
    PredictionRun,
    ThresholdVersion,
)
from warning_center.services import run_batch_prediction


class Command(BaseCommand):
    help = "生成本地页面验收所需的最小演示数据"

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=88)
        parser.add_argument("--records", type=int, default=120)
        parser.add_argument("--students", type=int, default=60)
        parser.add_argument("--offerings", type=int, default=6)
        parser.add_argument(
            "--reset",
            action="store_true",
            help="清空业务演示数据后重新生成，仅用于可丢弃的本地数据库",
        )
        parser.add_argument("--yes", action="store_true")

    def handle(self, *args, **options):
        if options["reset"]:
            if not options["yes"]:
                raise CommandError("--reset 会清空业务演示数据，请同时传入 --yes")
            _reset_business_data()

        User = get_user_model()
        admin, _ = User.objects.get_or_create(username="admin-demo")
        admin.set_password("demo123456")
        admin.first_name = "周"
        admin.last_name = "教务"
        admin.is_staff = True
        admin.is_superuser = True
        admin.save()
        UserProfile.objects.update_or_create(
            user=admin,
            defaults={"role": UserProfile.Role.ADMIN},
        )
        teacher, _ = User.objects.get_or_create(username="teacher-demo")
        teacher.set_password("demo123456")
        teacher.first_name = "林"
        teacher.last_name = "老师"
        teacher.save()
        UserProfile.objects.update_or_create(
            user=teacher,
            defaults={"role": UserProfile.Role.TEACHER},
        )

        seed = options["seed"]
        summary = generate_synthetic_dataset(
            actor=teacher,
            seed=seed,
            student_count=options["students"],
            offering_count=options["offerings"],
            record_count=options["records"],
        )
        training = train_and_compare_models(
            actor=admin,
            seed=42,
            n_estimators=30,
        )
        model = activate_model(training.selected, admin)
        threshold, _ = ThresholdVersion.objects.get_or_create(
            version="v1",
            defaults={
                "red_threshold": Decimal("0.70"),
                "yellow_threshold": Decimal("0.45"),
                "blue_threshold": Decimal("0.25"),
                "state": ThresholdVersion.State.ACTIVE,
                "rationale": "本地演示默认阈值",
            },
        )
        if threshold.state != ThresholdVersion.State.ACTIVE:
            threshold.state = ThresholdVersion.State.ACTIVE
            threshold.save(update_fields=["state"])

        runs = []
        for snapshot in FeatureSnapshot.objects.filter(status="READY").order_by("pk"):
            runs.append(
                run_batch_prediction(
                    snapshot_id=snapshot.pk,
                    model_version_id=model.pk,
                    threshold_version_id=threshold.pk,
                    actor=teacher,
                    request_key=f"demo-prediction-{snapshot.pk}",
                ).run
            )

        first_run = runs[0]
        warnings = list(first_run.records.order_by("-probability")[:3])
        if warnings:
            case = acknowledge_warning(warnings[0].pk, teacher).case
            record_intervention(
                case.pk,
                teacher,
                target_status="IN_PROGRESS",
                measure_summary="安排课后辅导并检查作业完成情况",
                progress="已联系学生",
            )
        if len(warnings) > 1:
            acknowledge_warning(warnings[1].pk, teacher)
        if len(warnings) > 2:
            completed_case = acknowledge_warning(
                warnings[2].pk,
                teacher,
            ).case
            record_intervention(
                completed_case.pk,
                teacher,
                target_status="IN_PROGRESS",
                measure_summary="安排阶段辅导并跟踪作业",
                progress="已完成第一次辅导",
            )
            record_intervention(
                completed_case.pk,
                teacher,
                target_status="COMPLETED",
                measure_summary="完成阶段辅导和作业检查",
                progress="学生作业完成率已回升",
            )

        followup_batch = DatasetBatch.objects.create(
            import_type=DatasetBatch.ImportType.FOLLOW_UP,
            uploaded_by=teacher,
            source_file=f"dataset_batches/demo-followup-{seed}.csv",
            original_filename=f"demo-followup-{seed}.csv",
            file_sha256=hashlib.sha256(
                f"demo-followup-{seed}".encode("utf-8")
            ).hexdigest(),
            file_size=len(training.split.test),
            status=DatasetBatch.Status.VALIDATED,
        )
        outcomes = HistoricalOutcome.objects.filter(
            enrollment__course_offering=first_run.snapshot.course_offering
        )
        matched_enrollment_ids = set(
            first_run.records.values_list("enrollment_id", flat=True)
        )
        followup_count = 0
        for outcome in outcomes:
            if outcome.enrollment_id not in matched_enrollment_ids:
                continue
            FollowUpResult.objects.create(
                batch=followup_batch,
                enrollment=outcome.enrollment,
                final_total_score=outcome.final_total_score,
                published_at=outcome.published_at + timedelta(days=1),
            )
            followup_count += 1
        followup_batch.total_rows = followup_count
        followup_batch.valid_rows = followup_count
        followup_batch.invalid_rows = 0
        followup_batch.save(
            update_fields=[
                "total_rows",
                "valid_rows",
                "invalid_rows",
                "updated_at",
            ]
        )
        evaluate_predictions(first_run.pk, followup_batch.pk, teacher)

        self.stdout.write(
            self.style.SUCCESS(
                "演示数据已生成。"
                f" 教师账号 teacher-demo / demo123456；"
                f" 教务账号 admin-demo / demo123456；"
                f" {summary['students']} 学生、{summary['records']} 条记录。"
            )
        )


@transaction.atomic
def _reset_business_data():
    for model in (
        AuditEvent,
        EvaluationResult,
        InterventionUpdate,
        InterventionCase,
        FollowUpResult,
        PredictionRecord,
        PredictionRun,
        DatasetError,
        ProcessRecord,
        HistoricalOutcome,
        FeatureRecord,
        FeatureSnapshot,
        Enrollment,
        CourseOffering,
        Student,
        Course,
        Term,
        ModelVersion,
        ThresholdVersion,
        DatasetBatch,
    ):
        model.objects.all().delete()
