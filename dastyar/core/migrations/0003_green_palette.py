"""
تم پیش‌فرض به تم سبز اپ قدیمی تغییر کرد (docs/palette-change-2026-11-28.md).
رنگ‌های پیش‌فرض قبلی در تم‌های ذخیره‌شده با مقادیر جدید جایگزین می‌شوند؛ مرجانی هیچ‌جا نمی‌ماند.
"""

from django.db import migrations

OLD_TO_NEW = {
    "primary": ("#E8795B", "#176A5B"),
    "background": ("#F7EFE6", "#F4F6F5"),
    "text": ("#2F3532", "#243D42"),
}


def forwards(apps, schema_editor):
    UserTheme = apps.get_model("core", "UserTheme")
    for field, (old, new) in OLD_TO_NEW.items():
        UserTheme.objects.filter(**{f"{field}__iexact": old}).update(**{field: new})
    # مرجانی در هیچ فیلدی نمی‌ماند
    for field in OLD_TO_NEW:
        UserTheme.objects.filter(**{f"{field}__iexact": "#E8795B"}).update(**{field: OLD_TO_NEW[field][1]})


class Migration(migrations.Migration):
    dependencies = [("core", "0002_membership_uniq_active_membership_per_user")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
