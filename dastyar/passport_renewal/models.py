"""
اطلاعات اختصاصی تمدید گذرنامه: پیش‌نویس فرم ۰۰۱ هر پرونده (معماری ۵.۲).
اطلاعات به‌صورت ساخت‌یافته نگه داشته می‌شود، نه در یک ساختار بی‌قاعده.
"""

from django.conf import settings
from django.db import models

from dastyar.cases.models import Case
from dastyar.documents.models import DocumentAttachment


class Gender(models.TextChoices):
    MALE = "مرد", "مرد"
    FEMALE = "زن", "زن"


class ResidenceType(models.TextChoices):
    """گزینه‌های رسمی فرم (چک‌لیست بند ۷۳)."""

    WORK = "ویزای کار", "اقامت موقت — ویزای کار"
    STUDENT = "ویزای دانشجویی", "اقامت موقت — ویزای دانشجویی"
    TOURIST = "ویزای توریستی", "اقامت موقت — ویزای توریستی"
    J1 = "ویزای J-1", "اقامت موقت — ویزای J-1"
    OTHER = "غیره", "اقامت موقت — غیره"
    PR_CARD = "کارت اقامت دائم", "اقامت دائم — کارت اقامت دائم"
    CITIZENSHIP = "تابعیت", "اقامت دائم — تابعیت"


PERMANENT_TYPES = (ResidenceType.PR_CARD, ResidenceType.CITIZENSHIP)


class Education(models.TextChoices):
    BELOW_DIPLOMA = "زیر دیپلم", "زیر دیپلم"
    DIPLOMA = "دیپلم", "دیپلم"
    # فوق دیپلم ذخیره می‌شود ولی تیک رسمی ندارد؛ هیچ تیک دیگری حدس زده نمی‌شود (بند ۱۰۱).
    ASSOCIATE = "فوق دیپلم", "فوق دیپلم"
    BACHELOR = "لیسانس", "لیسانس"
    MASTER = "فوق لیسانس", "فوق لیسانس"
    DOCTORATE = "دکتری", "دکتری"


class Military(models.TextChoices):
    ABSENT = "مشمول غایب", "مشمول غایب"
    DEFERRED = "معافیت تحصیلی/موقت", "معافیت تحصیلی/موقت"
    DONE = "پایان خدمت/معافیت دائم", "پایان خدمت/معافیت دائم"


class YesNo(models.TextChoices):
    YES = "بله", "بله"
    NO = "خیر", "خیر"


class Form001Draft(models.Model):
    """پیش‌نویس جاری فرم ۰۰۱. هر ذخیره نهایی یک FormVersion تغییرناپذیر می‌سازد."""

    case = models.OneToOneField(Case, on_delete=models.PROTECT, primary_key=True, related_name="form001")

    # مشخصات فردی
    first_name = models.CharField("نام", max_length=100, blank=True)
    last_name = models.CharField("نام خانوادگی", max_length=100, blank=True)
    first_en = models.CharField("نام (انگلیسی)", max_length=100, blank=True)
    last_en = models.CharField("نام خانوادگی (انگلیسی)", max_length=100, blank=True)
    father = models.CharField("نام پدر", max_length=100, blank=True)
    father_en = models.CharField("نام پدر (انگلیسی)", max_length=100, blank=True)
    national_id = models.CharField("کد ملی", max_length=10, blank=True)
    birth_number = models.CharField("شماره شناسنامه", max_length=20, blank=True)
    parent_declarant_name = models.CharField("نام کامل والد برای اظهار پایین فرم", max_length=120, blank=True)
    birth_date = models.CharField("تاریخ تولد (شمسی)", max_length=10, blank=True)
    birth_place = models.CharField("محل تولد", max_length=100, blank=True)
    issue_place = models.CharField("محل صدور", max_length=100, blank=True)
    gender = models.CharField("جنسیت", max_length=8, choices=Gender.choices, blank=True)

    # نشانی و تماس (بدون صندوق پستی)
    address = models.CharField("نشانی خیابان", max_length=200, blank=True)
    unit = models.CharField("شماره واحد", max_length=20, blank=True)
    city = models.CharField("شهر", max_length=100, blank=True)
    province = models.CharField("استان / ایالت", max_length=100, blank=True)
    postal = models.CharField("کد پستی", max_length=12, blank=True)
    phone = models.CharField("تلفن همراه", max_length=32, blank=True)
    home_phone = models.CharField("تلفن منزل", max_length=32, blank=True)
    email = models.EmailField("ایمیل", blank=True)

    # اقامت و تابعیت
    residence_type = models.CharField("نوع اقامت", max_length=32, choices=ResidenceType.choices, blank=True)
    residence_other = models.CharField("توضیح اقامت (غیره)", max_length=200, blank=True)
    residence_basis = models.CharField("نحوه اخذ اقامت", max_length=200, blank=True)
    foreign_citizen = models.CharField("تابعیت خارجی", max_length=4, choices=YesNo.choices, blank=True)
    asylum = models.CharField("پناهندگی", max_length=4, choices=YesNo.choices, blank=True)
    asylum_reason = models.TextField("دلیل و نحوه اخذ پناهندگی", blank=True)

    # تحصیلات و اطلاعات تکمیلی
    education = models.CharField("آخرین مدرک تحصیلی", max_length=16, choices=Education.choices, blank=True)
    military = models.CharField("وضعیت مشمولیت", max_length=32, choices=Military.choices, blank=True)
    last_exit_date = models.CharField("تاریخ آخرین خروج (شمسی)", max_length=10, blank=True)
    last_exit_border = models.CharField("آخرین مرز خروج", max_length=100, blank=True)
    last_exit_border_other = models.CharField("مرز خروج (سایر)", max_length=100, blank=True)
    form_date = models.CharField("تاریخ فرم (شمسی)", max_length=10, blank=True)

    # تصویر مدرک اقامت در قاب سمت چپ فرم (بند ۴۴)
    residence_image = models.ForeignKey(
        DocumentAttachment, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        verbose_name="تصویر مدرک اقامت",
    )
    residence_image_omitted = models.BooleanField("خالی‌ماندن قاب تصویر تأیید شد", default=False)
    # انتخاب نیمه بالا یا پایین تصویر (بند ۴۴)؛ جلو یا پشت کارت با انتخاب همان صفحه مدرک است.
    residence_image_crop = models.CharField(
        "بخشی از تصویر", max_length=8, default="full",
        choices=[("full", "کل تصویر"), ("top", "نیمه بالا"), ("bottom", "نیمه پایین")],
    )

    # پیشنهادهای ردشده: {فیلد: مقداری که رد شد}. همان مقدار دوباره پیشنهاد نمی‌شود (بند ۳: تأیید، رد یا اصلاح).
    dismissed = models.JSONField(default=dict, blank=True)

    # فیلدهای اجباری که خالی‌ماندنشان صریحاً تأیید شده (بند ۳۸)
    confirmed_blank = models.JSONField(default=list, blank=True)
    # فیلدهای پیشنهادی که باید جداگانه تأیید شوند (مثلاً محل صدور، مرز پیش‌فرض)
    needs_review = models.JSONField(default=list, blank=True)

    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "پیش‌نویس فرم ۰۰۱"
        verbose_name_plural = "پیش‌نویس‌های فرم ۰۰۱"
