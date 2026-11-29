from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.models import UserProfile
from models.synthetic import generate_synthetic_dataset


class Command(BaseCommand):
    help = "生成可复现的模拟学生、课程班、特征快照和历史结果"

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--students", type=int, default=1500)
        parser.add_argument("--offerings", type=int, default=24)
        parser.add_argument("--records", type=int, default=5000)
        parser.add_argument("--username", default="synthetic-admin")

    def handle(self, *args, **options):
        user, _ = get_user_model().objects.get_or_create(
            username=options["username"],
            defaults={"is_staff": True, "is_superuser": True},
        )
        UserProfile.objects.update_or_create(
            user=user,
            defaults={"role": UserProfile.Role.ADMIN},
        )
        summary = generate_synthetic_dataset(
            actor=user,
            seed=options["seed"],
            student_count=options["students"],
            offering_count=options["offerings"],
            record_count=options["records"],
        )
        self.stdout.write(
            self.style.SUCCESS(
                "已生成模拟数据："
                f"{summary['students']} 名学生，"
                f"{summary['offerings']} 个课程班，"
                f"{summary['records']} 条记录，"
                f"不及格率 {summary['failure_rate']:.2%}，"
                f"数据指纹 {summary['data_fingerprint']}"
            )
        )
