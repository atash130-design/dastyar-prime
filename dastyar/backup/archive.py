"""
بایگانی پرونده بسته‌شده (چک‌لیست ۹۳). هنگام بسته‌شدن، بسته‌ای از مدارک اصلی و خلاصه پرونده ساخته و در خود اپ نگه
داشته می‌شود؛ نسخه در اپ باقی می‌ماند و پرونده همچنان قابل جست‌وجوست.

- مستقل از پشتیبان است.
- موفق یا ناموفق بودنش دیده می‌شود؛ تلاش دوباره همان رکورد را به‌روز می‌کند و نسخه تکراری نمی‌سازد.
- شکست بایگانی هرگز شرط بسته‌شدن پرونده را تغییر نمی‌دهد.
- ذخیره در گوگل درایو هنوز وصل نیست: اتصال خارجی بدون تصویب فعال نمی‌شود. وقتی وصل شد، فقط همین بسته بارگذاری می‌شود.
"""

import hashlib
import io
import json
import logging
import zipfile

from django.core.files.base import ContentFile
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.utils import timezone

from dastyar.cases.signals import case_closed
from dastyar.core.access import Permission, log_action, require
from dastyar.documents.models import DocumentAttachment

from .models import ArchiveRecord

log = logging.getLogger(__name__)


def _summary(case, files):
    c = case.customer
    return {
        "case_number": case.number, "tracking_code": case.tracking_code, "service": case.service.code,
        "status": case.status, "created_at": case.created_at.isoformat(), "archived_at": timezone.now().isoformat(),
        "customer": {"first_name_fa": c.first_name_fa, "last_name_fa": c.last_name_fa,
                     "first_name_en": c.first_name_en, "last_name_en": c.last_name_en},
        "files": files,
    }


def build_archive(case):
    """بسته بایگانی را می‌سازد (یا دوباره می‌سازد)؛ همیشه یک رکورد برای هر پرونده. استثنا بالا نمی‌دهد."""
    record, _ = ArchiveRecord.objects.get_or_create(case=case, defaults={"status": ArchiveRecord.FAILED})
    record.attempts += 1
    try:
        attachments = list(DocumentAttachment.objects.select_related("case_document__item", "stored_file")
                           .filter(case_document__case=case, set_aside_at__isnull=True).order_by("pk"))
        buf = io.BytesIO()
        listing = []
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
            for a in attachments:
                stored = a.stored_file
                with stored.file.open("rb") as fh:
                    data = fh.read()
                name = f"documents/{a.pk:05d} - {a.display_name}"
                if not name.lower().endswith(stored.extension.lower()):
                    name += stored.extension
                zf.writestr(name, data)
                listing.append({"name": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)})
            zf.writestr("case.json", json.dumps(_summary(case, listing), ensure_ascii=False, indent=1))
        data = buf.getvalue()
        if record.file:
            record.file.delete(save=False)
        record.file.save(f"{case.office_id}/{case.pk}.zip", ContentFile(data), save=False)
        record.sha256, record.size, record.file_count = hashlib.sha256(data).hexdigest(), len(data), len(listing)
        record.status, record.error, record.built_at = ArchiveRecord.BUILT, "", timezone.now()
    except Exception as exc:  # بایگانی نباید کاری را خراب کند؛ علت ثبت می‌شود
        log.exception("archive failed")
        record.status, record.error = ArchiveRecord.FAILED, (type(exc).__name__ + ": " + str(exc))[:300]
    record.save()
    return record


@receiver(case_closed)
def _on_closed(sender, case, membership=None, **kwargs):
    record = build_archive(case)
    if membership is not None:
        log_action(membership, "archive.built" if record.status == ArchiveRecord.BUILT else "archive.failed", case)


def retry_archive(membership, case):
    """تلاش دوباره برای پرونده بسته‌شده (فقط مسئول دفتر و مدیر)؛ همان رکورد به‌روز می‌شود."""
    require(membership, Permission.APPROVE_STEPS) if membership.role == "office_responsible" else require(
        membership, Permission.VIEW_FINANCE)
    if case.office_id != membership.office_id:
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    if case.is_open:
        raise PermissionDenied("پرونده هنوز بسته نشده است.")
    record = build_archive(case)
    log_action(membership, "archive.retried", case, status=record.status)
    return record
