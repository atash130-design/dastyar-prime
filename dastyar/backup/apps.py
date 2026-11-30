from django.apps import AppConfig


class BackupConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dastyar.backup"
    verbose_name = "پشتیبان، بازیابی و بایگانی"

    def ready(self):
        from . import archive  # noqa: F401  گوش‌دادن به بسته‌شدن پرونده
