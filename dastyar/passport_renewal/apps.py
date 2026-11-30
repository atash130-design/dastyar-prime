from django.apps import AppConfig


class PassportRenewalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dastyar.passport_renewal"
    verbose_name = "تمدید گذرنامه بزرگسال"

    def ready(self):
        from dastyar.services import registry

        from .definition import DEFINITION

        registry.register(DEFINITION)
        from . import form001  # noqa: F401  ثبت فرم ۰۰۱ در زیرساخت مشترک فرم‌ها
