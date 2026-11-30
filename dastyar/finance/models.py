"""
هزینه‌ها، پرداخت مشتری و تسویه (معماری فصل ۹؛ چک‌لیست ۴۷ تا ۵۱، ۸۳ تا ۸۷ و ۱۱۳).

سه موضوع مستقل و هرگز ادغام‌نشدنی:
۱) پرداخت و مانده‌حساب مشتری  ۲) تسویه دوطرفه مسئول دفتر و مدیر  ۳) مبلغ امانی دلار آمریکا.
مقدار خالی با صفر فرق دارد: ردیف ثبت‌نشده یعنی هنوز وارد نشده، نه صفر.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from dastyar.cases.models import Case
from dastyar.core.models import Role


class Currency(models.TextChoices):
    CAD = "CAD", "دلار کانادا"
    USD = "USD", "دلار آمریکا"


class EntryKind(models.TextChoices):
    OFFICE_FEE = "office_fee", "هزینه دفتر"
    POSTAGE = "postage", "پست"
    PHOTO = "photo", "خدمت عکس"
    OUTSIDE_SERVICE = "outside_service", "خدمات خارج"
    MONEY_ORDER_FEE = "money_order_fee", "کارمزد خدمت مانی‌اوردر"
    MONEY_ORDER_PRINCIPAL = "money_order_principal", "مبلغ اصلی مانی‌اوردر (امانی)"


# واحد پول هر قلم ثابت است؛ مبلغ امانی همیشه دلار آمریکا و بقیه دلار کانادا (بند ۸۶)
KIND_CURRENCY = {
    EntryKind.OFFICE_FEE: Currency.CAD,
    EntryKind.POSTAGE: Currency.CAD,
    EntryKind.PHOTO: Currency.CAD,
    EntryKind.OUTSIDE_SERVICE: Currency.CAD,
    EntryKind.MONEY_ORDER_FEE: Currency.CAD,
    EntryKind.MONEY_ORDER_PRINCIPAL: Currency.USD,
}
# خدمات خارج می‌تواند چند ردیف باشد؛ بقیه یک ردیف فعال برای هر پرونده
SINGLE_KINDS = [k.value for k in EntryKind if k != EntryKind.OUTSIDE_SERVICE]

RECEIVER_ROLES = (Role.OFFICE_RESPONSIBLE, Role.MANAGER)


class FinanceEntry(models.Model):
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="finance_entries")
    kind = models.CharField("نوع", max_length=32, choices=EntryKind.choices)
    amount = models.DecimalField("مبلغ", max_digits=12, decimal_places=2)
    currency = models.CharField("ارز", max_length=3, choices=Currency.choices)
    note = models.CharField("توضیح", max_length=200, blank=True)
    # تاریخچه اصلاح مبلغ: [{at, by_role, old, new, reason}]. ردیف حذف نمی‌شود؛ باطل می‌شود.
    history = models.JSONField(default=list, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "kind"], condition=Q(voided_at__isnull=True, kind__in=SINGLE_KINDS),
                name="uniq_active_finance_entry_kind",
            ),
            models.CheckConstraint(condition=Q(amount__gte=0), name="finance_entry_amount_non_negative"),
        ]

    @property
    def is_active(self):
        return self.voided_at is None


class PaymentMethod(models.TextChoices):
    CASH = "cash", "نقد"
    ETRANSFER = "etransfer", "ای‌ترنسفر"


class CustomerPayment(models.Model):
    """پرداخت مشتری. گیرنده پول تعیین‌کننده جهت بدهی تسویه است."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="customer_payments")
    amount = models.DecimalField("مبلغ", max_digits=12, decimal_places=2)
    currency = models.CharField("ارز", max_length=3, choices=Currency.choices)
    method = models.CharField("روش", max_length=16, choices=PaymentMethod.choices)
    received_by = models.CharField("دریافت‌کننده", max_length=32, choices=[(r.value, r.label) for r in RECEIVER_ROLES])
    paid_on = models.DateField("تاریخ پرداخت")
    note = models.CharField("توضیح", max_length=200, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["paid_on", "pk"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="customer_payment_amount_positive")]

    @property
    def is_active(self):
        return self.voided_at is None


class CaseShare(models.Model):
    """درصد سهم مسئول دفتر از هزینه واقعی دفتر. فقط مدیر ثبت می‌کند و پیش‌فرض ندارد (بند ۴۹)."""

    case = models.OneToOneField(Case, on_delete=models.PROTECT, related_name="finance_share")
    percent = models.DecimalField("درصد", max_digits=5, decimal_places=2, null=True, blank=True)
    history = models.JSONField(default=list, blank=True)  # [{at, old, new}]
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    set_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(percent__isnull=True) | Q(percent__gte=0, percent__lte=100),
                                   name="case_share_percent_range"),
        ]


class SettlementMark(models.Model):
    """«تسویه شد؟» (بند ۸۵). مبلغ لحظه تسویه نگه داشته می‌شود تا تغییر بعدی بی‌صدا نماند."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="settlement_marks")
    # تسویه به‌ازای هر پرداخت رسیده است (جواب CTO به سؤال ۱ قدم ۷)
    payment = models.OneToOneField(CustomerPayment, on_delete=models.PROTECT, related_name="settlement_mark")
    direction = models.CharField(max_length=64)  # مثلاً "office_responsible>manager"
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    settled_at = models.DateTimeField()
    settled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
