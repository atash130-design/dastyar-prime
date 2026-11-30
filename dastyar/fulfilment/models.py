"""
ثبت میخک، ارسال و پیگیری (معماری فصل ۱۰؛ چک‌لیست ۵۲ تا ۵۶، ۵۹، ۷۹، ۸۰، ۱۱۰، ۱۱۱).
ثبت میخک را کاربر انجام می‌دهد؛ اپ فقط رسید، کد رهگیری، ارسال‌ها و پیگیری‌ها را نگه می‌دارد.
هیچ اتصال خارجی (میخک، UPS) ساخته نمی‌شود.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from dastyar.cases.models import Case
from dastyar.core.models import Membership
from dastyar.documents.models import StoredFile


class MikhakRegistration(models.Model):
    case = models.OneToOneField(Case, on_delete=models.PROTECT, related_name="mikhak_registration")
    receipt = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="+")
    tracking_code = models.CharField("کد رهگیری", max_length=64)
    registered_on = models.DateField("تاریخ ثبت")
    saved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    saved_at = models.DateTimeField(auto_now=True)


class ShipmentKind(models.TextChoices):
    INITIAL = "initial", "ارسال بسته اولیه به واشنگتن"
    NEW_PASSPORT = "new_passport", "ارسال گذرنامه جدید به مشتری"


class Speed(models.TextChoices):
    NORMAL = "normal", "عادی (۴ هفته)"
    URGENT = "urgent", "فوری"


class Shipment(models.Model):
    """ارسال با UPS. ارسال بسته اولیه و ارسال گذرنامه جدید دو اقدام جدا هستند (بند ۱۱۰)."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="shipments")
    kind = models.CharField(max_length=16, choices=ShipmentKind.choices)
    carrier = models.CharField(max_length=16, default="UPS")
    tracking_number = models.CharField("شماره رهگیری UPS", max_length=64, blank=True)
    shipped_on = models.DateField("تاریخ ارسال")
    speed = models.CharField(max_length=8, choices=Speed.choices, blank=True)
    note = models.CharField(max_length=200, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["shipped_on", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["case", "kind"], condition=Q(voided_at__isnull=True), name="uniq_active_shipment_kind"),
        ]


class LetterKind(models.TextChoices):
    MIKHAK = "mikhak_deficiency", "نامه رفع نقص از میخک"
    WASHINGTON = "washington_deficiency", "نامه رفع نقص از واشنگتن"
    OTHER = "other", "نوع دیگر"


class DeficiencyLetter(models.Model):
    """نامه رفع نقص با نوع صحیح ذخیره می‌شود و پیگیری همان روز می‌سازد (بند ۵۶)."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="deficiency_letters")
    kind = models.CharField(max_length=32, choices=LetterKind.choices)
    received_on = models.DateField("تاریخ دریافت")
    note = models.CharField("خلاصه نقص", max_length=300)
    file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_on", "-pk"]


class FollowUp(models.Model):
    """پیگیری: عنوان، مسئول و موعد (بند ۵۹). کاربر انجام‌شدن را علامت می‌زند."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="follow_ups")
    title = models.CharField("عنوان", max_length=200)
    assignee = models.ForeignKey(Membership, on_delete=models.PROTECT, null=True, blank=True, related_name="follow_ups")
    due_date = models.DateField("موعد")
    # منبع خودکار: receipt، shipment_initial، shipment_new، letter؛ دستی: خالی
    source = models.CharField(max_length=32, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "pk"]
        indexes = [models.Index(fields=["due_date"])]
