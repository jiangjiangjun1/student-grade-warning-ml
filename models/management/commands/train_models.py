from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from models.training import train_and_compare_models


class Command(BaseCommand):
    help = "比较逻辑回归、随机森林和 XGBoost，并保存模型产物与指标"

    def add_arguments(self, parser):
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--estimators", type=int, default=100)
        parser.add_argument("--username", default="synthetic-admin")

    def handle(self, *args, **options):
        try:
            actor = get_user_model().objects.get(username=options["username"])
        except get_user_model().DoesNotExist as exc:
            raise CommandError("训练操作者不存在") from exc

        result = train_and_compare_models(
            actor=actor,
            seed=options["seed"],
            n_estimators=options["estimators"],
        )
        selected_metrics = result.selected.metrics["test"]
        self.stdout.write(
            self.style.SUCCESS(
                f"已训练 3 个模型；选中 {result.selected.get_algorithm_display()}，"
                f"测试集 Recall={selected_metrics['recall']:.4f}，"
                f"FPR={selected_metrics['false_positive_rate']:.4f}，"
                f"AUC={selected_metrics['auc']:.4f}"
            )
        )
