from django.apps import AppConfig


class WarningCenterConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'warning_center'
    label = 'warnings'
    verbose_name = '预警中心'
