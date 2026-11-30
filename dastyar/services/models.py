"""
مدیریت خدمات: هر خدمت در پایگاه داده یک ردیف دارد و هر دفتر
فعال یا غیرفعال بودن و تنظیمات نسخه‌دار خودش را برای آن خدمت دارد.
"""

from django.db import models

from dastyar.core.models import Office

from . import registry


class Service(models.Model):
    code = models.SlugField("شناسه خدمت", max_length=64, unique=True)
    title = models.CharField("عنوان خدمت", max_length=200)
    is_active = models.BooleanField("فعال در سامانه", default=False)

    class Meta:
        verbose_name = "خدمت"
        verbose_name_plural = "خدمات"

    def __str__(self):
        return self.title

    @property
    def definition(self):
        return registry.get(self.code)


class OfficeService(models.Model):
    """فعال بودن یک خدمت در یک دفتر."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="office_services")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="office_services")
    is_enabled = models.BooleanField("فعال در دفتر", default=False)

    class Meta:
        verbose_name = "خدمت دفتر"
        verbose_name_plural = "خدمات دفتر"
        constraints = [
            models.UniqueConstraint(fields=["office", "service"], name="uniq_office_service"),
        ]

    def __str__(self):
        return f"{self.service} — {self.office}"


def is_service_available(office, service):
    """خدمت باید هم در سامانه و هم در دفتر فعال باشد؛ و ماژول آن ثبت شده باشد."""
    if not service.is_active:
        return False
    try:
        registry.get(service.code)
    except LookupError:
        return False
    return OfficeService.objects.filter(office=office, service=service, is_enabled=True).exists()
