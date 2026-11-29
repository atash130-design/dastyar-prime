"""ثبت ردیف خدمت تمدید گذرنامه بزرگسال. فعال‌سازی در هر دفتر جداگانه انجام می‌شود."""

from django.db import migrations

CODE = "passport-renewal-adult"


def forwards(apps, schema_editor):
    Service = apps.get_model("services", "Service")
    Service.objects.update_or_create(
        code=CODE, defaults={"title": "تمدید گذرنامه بزرگسال", "is_active": True}
    )


def backwards(apps, schema_editor):
    # حذف نمی‌کنیم تا پرونده‌های تاریخی آسیب نبینند.
    pass


class Migration(migrations.Migration):
    dependencies = [("services", "0001_initial")]
    operations = [migrations.RunPython(forwards, backwards)]
