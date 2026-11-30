from django.apps import AppConfig


class DocumentsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dastyar.documents"
    verbose_name = "مدارک"

    def ready(self):
        # اتصال گیرنده سیگنال تشکیل پرونده
        from . import operations  # noqa: F401
