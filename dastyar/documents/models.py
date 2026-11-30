"""
مدارک و الگوها (هسته مشترک).

- الگوی مدارک هر دفتر و هر خدمت مستقل و نسخه‌دار است؛ نسخه منتشرشده تغییر نمی‌کند.
- هر پرونده نسخه الگوی زمان تشکیل خودش را نگه می‌دارد.
- فایل اصلی هرگز تغییر نمی‌کند و در پوشه مشتری می‌ماند تا بدون کپی دوباره استفاده شود.
"""

import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models

from dastyar.cases.models import Case
from dastyar.core.models import Office
from dastyar.customers.models import Customer
from dastyar.services.models import Service


class PrivateStorage(FileSystemStorage):
    """مخزن خصوصی: بدون نشانی عمومی وب؛ دسترسی فقط از مسیرهای کنترل‌شده اپ."""

    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        return None

    def url(self, name):
        raise ValueError("فایل‌های خصوصی نشانی عمومی ندارند.")


def private_storage():
    return PrivateStorage()


class DocumentTemplate(models.Model):
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="document_templates")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="document_templates")
    version = models.PositiveIntegerField("نسخه")
    is_current = models.BooleanField("نسخه جاری برای پرونده‌های جدید", default=True)
    reason = models.TextField("دلیل تغییر", blank=True)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "الگوی مدارک"
        verbose_name_plural = "الگوهای مدارک"
        ordering = ["office", "service", "version"]
        constraints = [
            models.UniqueConstraint(fields=["office", "service", "version"], name="uniq_template_version"),
            models.UniqueConstraint(
                fields=["office", "service"], condition=models.Q(is_current=True), name="uniq_current_template"
            ),
        ]

    def __str__(self):
        return f"{self.service} — نسخه {self.version}"


class TemplateItem(models.Model):
    """یک قلم مدرک در یک نسخه الگو. پس از انتشار تغییر نمی‌کند."""

    template = models.ForeignKey(DocumentTemplate, on_delete=models.PROTECT, related_name="items")
    code = models.SlugField("کد نوع مدرک", max_length=64)
    title = models.CharField("عنوان", max_length=200)
    is_required = models.BooleanField("اجباری")
    multi_page = models.BooleanField("چندصفحه‌ای", default=False)
    order = models.PositiveIntegerField("ترتیب")

    class Meta:
        verbose_name = "قلم الگو"
        verbose_name_plural = "اقلام الگو"
        ordering = ["order"]
        constraints = [
            models.UniqueConstraint(fields=["template", "code"], name="uniq_template_item_code"),
        ]

    def __str__(self):
        return self.title


class DocumentStatus(models.TextChoices):
    """شش وضعیت مصوب مدرک؛ مستقل از هفت وضعیت پرونده."""

    NOT_RECEIVED = "not_received", "دریافت نشده"
    RECEIVED = "received", "دریافت شده"
    UNDER_REVIEW = "under_review", "در حال بررسی"
    APPROVED = "approved", "تأیید شده"
    NEEDS_REPLACEMENT = "needs_replacement", "نیازمند جایگزینی"
    NOT_NEEDED = "not_needed", "لازم نیست"


class CaseDocument(models.Model):
    """وضعیت یک قلم مدرک در یک پرونده، بر اساس نسخه الگوی همان پرونده."""

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="documents")
    item = models.ForeignKey(TemplateItem, on_delete=models.PROTECT, related_name="case_documents")
    status = models.CharField(max_length=32, choices=DocumentStatus.choices, default=DocumentStatus.NOT_RECEIVED)
    status_changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    status_changed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "مدرک پرونده"
        verbose_name_plural = "مدارک پرونده"
        ordering = ["item__order"]
        constraints = [models.UniqueConstraint(fields=["case", "item"], name="uniq_case_document_item")]


class CaseTemplate(models.Model):
    """نسخه الگوی اختصاص‌یافته به پرونده هنگام تشکیل."""

    case = models.OneToOneField(Case, on_delete=models.PROTECT, primary_key=True, related_name="document_template")
    template = models.ForeignKey(DocumentTemplate, on_delete=models.PROTECT, related_name="case_links")


def _stored_file_path(instance, filename):
    return f"{instance.office_id}/{instance.customer_id}/{instance.id}{instance.extension}"


def _converted_file_path(instance, filename):
    return f"{instance.office_id}/{instance.customer_id}/{instance.id}.converted.jpg"


class StoredFile(models.Model):
    """فایل اصلی در پوشه مشتری. محتوا پس از ذخیره تغییر نمی‌کند."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="stored_files")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="stored_files")
    file = models.FileField(storage=private_storage, upload_to=_stored_file_path, max_length=300)
    # نسخه قابل نمایش برای فایل‌هایی که مرورگر نشان نمی‌دهد (HEIC → JPG). اصل فایل حفظ می‌شود.
    converted_file = models.FileField(
        storage=private_storage, upload_to=_converted_file_path, max_length=300, blank=True
    )
    extension = models.CharField(max_length=8)
    content_type = models.CharField(max_length=64)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    original_name = models.CharField("نام اصلی فایل", max_length=255)
    short_id = models.CharField("شناسه ۶ حرفی", max_length=6)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    @property
    def working_file(self):
        return self.converted_file if self.converted_file else self.file

    @property
    def working_extension(self):
        return ".jpg" if self.converted_file else self.extension

    @property
    def working_content_type(self):
        return "image/jpeg" if self.converted_file else self.content_type

    @property
    def is_pdf(self):
        return self.content_type == "application/pdf"

    class Meta:
        verbose_name = "فایل"
        verbose_name_plural = "فایل‌ها"
        constraints = [models.UniqueConstraint(fields=["office", "short_id"], name="uniq_file_short_id")]


class DocumentAttachment(models.Model):
    """اتصال یک فایل (یا یک صفحه) به یک مدرک پرونده. کنارگذاری قابل بازگرداندن است."""

    case_document = models.ForeignKey(CaseDocument, on_delete=models.PROTECT, related_name="attachments")
    stored_file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name="attachments")
    page_number = models.PositiveIntegerField("شماره صفحه", default=1)
    display_name = models.CharField("نام مرتبط", max_length=300)
    attached_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    attached_at = models.DateTimeField(auto_now_add=True)
    # ناحیه‌ای از تصویر که کنار فیلدهای فرم نشان داده می‌شود (مختصات نسبی ۰ تا ۱): {"x","y","w","h"}.
    # تصویر کامل همیشه در پرونده می‌ماند؛ این فقط نمای متمرکز است.
    focus_region = models.JSONField(null=True, blank=True)
    page_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    page_approved_at = models.DateTimeField(null=True, blank=True)
    set_aside_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    set_aside_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "پیوست مدرک"
        verbose_name_plural = "پیوست‌های مدرک"
        ordering = ["page_number", "attached_at"]

    @property
    def is_active(self):
        return self.set_aside_at is None


class DocumentReading(models.Model):
    """
    نتیجه خواندن محلی یک مدرک (فعلاً MRZ گذرنامه). خواندن در مرورگر کاربر انجام می‌شود (cto-answers-13)؛
    سرور فقط متن MRZ را می‌گیرد، خودش دوباره اعتبارسنجی می‌کند و نتیجه را نگه می‌دارد.
    خواندن نامعتبر هرگز پیشنهادی نمی‌سازد؛ برای اندازه‌گیری میزان موفقیت نگه داشته می‌شود.
    """

    METHOD_OCR = "ocr"
    METHOD_PDF_TEXT = "pdf_text"

    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="readings")
    attachment = models.ForeignKey(DocumentAttachment, on_delete=models.PROTECT, related_name="readings")
    kind = models.CharField(max_length=16, default="mrz")
    valid = models.BooleanField()
    data = models.JSONField()
    method = models.CharField(max_length=16, choices=[(METHOD_OCR, "OCR"), (METHOD_PDF_TEXT, "متن PDF")], default=METHOD_OCR)
    confidence = models.FloatField("اطمینان OCR (۰ تا ۱۰۰)", null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=1)
    # اندازه‌گیری سرعت روی دستگاه‌های دفتر (cto-answers-13: اول اندازه‌گیری، بعد هدف)؛ میلی‌ثانیه
    load_ms = models.PositiveIntegerField("بارگذاری موتور", null=True, blank=True)
    recognize_ms = models.PositiveIntegerField("زمان خواندن", null=True, blank=True)
    total_ms = models.PositiveIntegerField("کل زمان از کلیک تا نتیجه", null=True, blank=True)
    client_info = models.CharField("مرورگر و سیستم", max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "خواندن مدرک"
        verbose_name_plural = "خواندن‌های مدرک"
        ordering = ["-created_at"]
