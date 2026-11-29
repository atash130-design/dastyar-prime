"""
پرونده‌ها (هسته مشترک): شماره‌گذاری مستقل هر دفتر، وضعیت، تخصیص و تأیید مراحل.

وضعیت‌ها از گردش کار ثبت‌شده همان خدمت می‌آیند، نه از کد هسته.
"""

import uuid

from django.conf import settings
from django.db import models

from dastyar.core.models import Membership, Office
from dastyar.customers.models import Customer
from dastyar.services.models import Service


class CaseCounter(models.Model):
    """آخرین شماره پرونده هر دفتر. هرگز صفر و تکرار نمی‌شود؛ بازنشانی سالانه ندارد."""

    office = models.OneToOneField(Office, on_delete=models.PROTECT, primary_key=True, related_name="case_counter")
    last_number = models.PositiveBigIntegerField(default=0)

    class Meta:
        verbose_name = "شمارنده پرونده"
        verbose_name_plural = "شمارنده‌های پرونده"


class Case(models.Model):
    # شناسه داخلی یکتا، مستقل از شماره نمایشی (شماره نمایشی در دو دفتر می‌تواند یکسان باشد).
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="cases")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="cases")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="cases")
    sequence = models.PositiveBigIntegerField("شماره ترتیبی دفتر")
    number = models.CharField("شماره پرونده", max_length=140)
    tracking_code = models.CharField("کد رهگیری", max_length=64, blank=True)
    status = models.CharField("وضعیت", max_length=64)
    is_open = models.BooleanField(default=True)
    note = models.TextField("یادداشت", blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "پرونده"
        verbose_name_plural = "پرونده‌ها"
        constraints = [
            models.UniqueConstraint(fields=["office", "sequence"], name="uniq_case_office_sequence"),
            # جلوگیری از پرونده باز تکراری برای همان شخص و همان خدمت، حتی در درخواست‌های هم‌زمان.
            models.UniqueConstraint(
                fields=["customer", "service"],
                condition=models.Q(is_open=True),
                name="uniq_open_case_customer_service",
            ),
        ]

    def __str__(self):
        return self.number

    @property
    def display_name(self):
        """کد رهگیری به نام تکمیلی اضافه می‌شود؛ شماره اصلی تغییر نمی‌کند."""
        return f"{self.number} ({self.tracking_code})" if self.tracking_code else self.number

    @property
    def workflow(self):
        return self.service.definition.workflow

    @property
    def status_title(self):
        return self.workflow.title_of(self.status)


class CaseAssignment(models.Model):
    """تخصیص پرونده به یک عضو و سابقه تغییر آن."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="assignments")
    membership = models.ForeignKey(Membership, on_delete=models.PROTECT, related_name="assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    assigned_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "تخصیص"
        verbose_name_plural = "تخصیص‌ها"
        constraints = [
            models.UniqueConstraint(
                fields=["case", "membership"],
                condition=models.Q(ended_at__isnull=True),
                name="uniq_active_assignment",
            ),
        ]


class StatusApproval(models.Model):
    """تأیید تغییر مرحله: حساب تأییدکننده، زمان و وضعیت‌ها."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="status_approvals")
    from_status = models.CharField(max_length=64)
    to_status = models.CharField(max_length=64)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تأیید مرحله"
        verbose_name_plural = "تأیید مراحل"
        ordering = ["approved_at"]
