"""نسخه‌های ذخیره‌شده فرم‌ها (مشترک برای همه فرم‌ها). نسخه ذخیره‌شده هرگز تغییر نمی‌کند."""

from django.conf import settings
from django.db import models

from dastyar.cases.models import Case


class FormVersion(models.Model):
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="form_versions")
    form_code = models.CharField(max_length=64)
    template_label = models.CharField("نسخه قالب", max_length=32)
    number = models.PositiveIntegerField("شماره نسخه")
    data = models.JSONField("اطلاعات تأییدشده")
    confirmed_blank = models.JSONField("فیلدهای خالی تأییدشده", default=list)
    saved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نسخه فرم"
        verbose_name_plural = "نسخه‌های فرم"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["case", "form_code", "number"], name="uniq_form_version_number"),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("نسخه ذخیره‌شده فرم قابل تغییر نیست.")
        super().save(*args, **kwargs)
