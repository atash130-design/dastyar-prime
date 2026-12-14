from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("passport_renewal", "0004_autofill_provenance")]
    operations = [
        migrations.AddField(
            model_name="form001draft",
            name="parent_declarant_name",
            field=models.CharField("نام کامل والد برای اظهار پایین فرم", max_length=120, blank=True),
        ),
    ]
