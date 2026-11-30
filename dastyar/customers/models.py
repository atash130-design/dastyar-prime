"""مشتریان: هر مشتری متعلق به یک دفتر است."""

import uuid

from django.db import models

from dastyar.core.models import Office

from .validators import normalize_digits, validate_national_id


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="customers")
    # چهار مشخصه تشکیل پرونده (فصل ۶.۳)
    first_name_fa = models.CharField("نام فارسی", max_length=100, blank=True)
    last_name_fa = models.CharField("نام خانوادگی فارسی", max_length=100, blank=True)
    first_name_en = models.CharField("نام انگلیسی", max_length=100)
    last_name_en = models.CharField("نام خانوادگی انگلیسی", max_length=100)
    # منبع نام انگلیسی (docs/cto-answers-9.md): نام لاتین فقط از گذرنامه می‌آید و هرگز از برگردان فارسی
    # ساخته نمی‌شود. بدون منبع، نام لاتین پیشنهاد خودکار فرم ۰۰۱ نمی‌شود.
    LATIN_FROM_PASSPORT_ENTRY = "passport_entry"  # دفتر هنگام تشکیل پرونده عیناً از گذرنامه وارد کرده
    LATIN_FROM_PASSPORT_READING = "passport_reading"  # خواندن خودکار گذرنامه (MRZ / صفحه مشخصات)، قدم ۵
    LATIN_SOURCES = (LATIN_FROM_PASSPORT_ENTRY, LATIN_FROM_PASSPORT_READING)
    latin_name_source = models.CharField(
        "منبع نام انگلیسی", max_length=24, blank=True,
        choices=[(LATIN_FROM_PASSPORT_ENTRY, "واردشده از گذرنامه هنگام تشکیل پرونده"),
                 (LATIN_FROM_PASSPORT_READING, "خوانده‌شده از گذرنامه")],
    )
    # کلید اصلی تشخیص مشتری تکراری (تصمیم CTO). ممکن است هنوز وارد نشده باشد.
    national_id = models.CharField("کد ملی", max_length=10, blank=True, validators=[validate_national_id])
    phone_mobile = models.CharField("تلفن همراه", max_length=32, blank=True)
    phone_home = models.CharField("تلفن منزل", max_length=32, blank=True)
    email = models.EmailField("ایمیل", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مشتری"
        verbose_name_plural = "مشتریان"
        indexes = [models.Index(fields=["office", "last_name_en"])]
        constraints = [
            models.UniqueConstraint(
                fields=["office", "national_id"],
                condition=~models.Q(national_id=""),
                name="uniq_customer_national_id_per_office",
            ),
        ]

    def save(self, *args, **kwargs):
        # ذخیره لاتین (قانون اعداد)؛ نمایش فارسی در لایه رابط کاربری است.
        self.national_id = normalize_digits(self.national_id)
        self.phone_mobile = normalize_digits(self.phone_mobile)
        self.phone_home = normalize_digits(self.phone_home)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.first_name_fa} {self.last_name_fa}"
