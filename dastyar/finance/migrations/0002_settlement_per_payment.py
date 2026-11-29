import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """تسویه به‌ازای هر پرداخت رسیده (جواب CTO سؤال ۱ قدم ۷). علامت‌های قبلی تسویه‌ی کل پرونده بودند و دیگر معنا ندارند."""

    dependencies = [
        ("cases", "0001_initial"),
        ("finance", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.DeleteModel(name="SettlementMark"),
        migrations.CreateModel(
            name="SettlementMark",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("direction", models.CharField(max_length=64)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("settled_at", models.DateTimeField()),
                ("case", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="settlement_marks", to="cases.case")),
                ("payment", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="settlement_mark", to="finance.customerpayment")),
                ("settled_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
