"""رکورد پشتیبان‌ها و بایگانی پرونده‌های بسته‌شده (معماری فصل ۱۲؛ چک‌لیست ۶۰، ۹۳ و ۱۲۱.۱۰)."""

from django.db import models

from dastyar.cases.models import Case
from dastyar.documents.models import private_storage


class BackupRecord(models.Model):
    """هر تلاش پشتیبان‌گیری (موفق یا ناموفق) ثبت می‌شود تا شکست دیده شود. پیام خطا بدون رمز یا اطلاعات حساس است."""

    KIND_DB = "db"
    KIND_FULL = "full"
    kind = models.CharField(max_length=8, choices=[(KIND_DB, "پایگاه داده"), (KIND_FULL, "کامل (پایگاه داده و مدارک)")])
    ok = models.BooleanField()
    path = models.CharField(max_length=500, blank=True)
    size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    error = models.CharField(max_length=500, blank=True)
    manifest = models.JSONField(default=dict, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    restore_checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class ArchiveRecord(models.Model):
    """بایگانی پرونده بسته‌شده. مستقل از پشتیبان؛ شکستش پرونده را باز نمی‌کند و تلاش دوباره نسخه تکراری نمی‌سازد."""

    BUILT, FAILED = "built", "failed"
    case = models.OneToOneField(Case, on_delete=models.PROTECT, related_name="archive")
    status = models.CharField(max_length=8, choices=[(BUILT, "ساخته شد"), (FAILED, "ناموفق")])
    file = models.FileField(storage=private_storage, upload_to="archive/", max_length=300, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    size = models.PositiveBigIntegerField(default=0)
    file_count = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=500, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    # ذخیره در گوگل درایو هنوز وصل نیست (اتصال خارجی بدون تصویب فعال نمی‌شود)؛ نسخه محلی ساخته می‌شود
    drive_status = models.CharField(max_length=16, default="not_connected")
    built_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
