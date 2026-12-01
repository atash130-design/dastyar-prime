"""
«دانلود نسخه پرونده» (گزارش آزمون دفتر ۱ دسامبر ۲۰۲۶، مورد ۶): یک ZIP برای ذخیره روی کامپیوتر دفتر.
محتوا: مدارک پرونده (با نام‌گذاری خودکار اپ) + PDF فرم ۰۰۱ + رسید میخک + خلاصه داده‌های پرونده.
این یک نسخه محلی اضافه است؛ بایگانی گوگل‌درایو و پشتیبان سامانه جدا هستند.
خلاصه فقط چیزی را دارد که همان کاربر در اپ می‌بیند: اطلاعات مالی فقط برای نقش دارای دسترسی مالی.
"""

import io
import json
import zipfile

from django.core.exceptions import ValidationError
from django.utils import timezone

from dastyar.cases.operations import get_case
from dastyar.core.access import Permission, log_action, scope_for
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentAttachment


def _safe(name):
    return name.replace("/", "-").replace("\\", "-").strip() or "file"


def _form_part(membership, case):
    """PDF فرم ۰۰۱: آخرین نسخه تأییدشده؛ اگر نیست، پیش‌نویس با مقدارهای تأییدشده (برچسب پیش‌نویس)."""
    from dastyar.officialforms.models import FormVersion
    from dastyar.passport_renewal import form001, form001_ops

    version = FormVersion.objects.filter(case=case, form_code=form001.FORM_CODE).order_by("-number").first()
    if version is not None and version.pdf_file:
        with version.pdf_file.open("rb") as fh:
            return f"فرم 001 - نسخه {version.number}.pdf", fh.read(), {"kind": "confirmed", "number": version.number,
                                                                    "saved_at": version.saved_at.isoformat(), "data": version.data}
    try:
        pdf_bytes, pending = form001_ops.print_pdf(membership, case)
    except (ValidationError, Exception):  # قالب یا تصویر مشکل داشت: خلاصه می‌گوید
        return None, None, {"kind": "none"}
    return "فرم 001 - پیش‌نویس (تأییدنشده).pdf", pdf_bytes, {"kind": "draft", "not_confirmed": list(pending)}


def build_case_export(membership, case_id):
    case = get_case(membership, case_id)
    docs.case_documents(membership, case)  # مجوز مشاهده مدارک
    customer = case.customer
    files, listing = [], []
    attachments = (DocumentAttachment.objects.select_related("case_document__item", "stored_file")
                   .filter(case_document__case=case, set_aside_at__isnull=True).order_by("case_document__item__order", "page_number"))
    hidden = docs.hidden_codes(case)
    for a in attachments:
        if a.case_document.item.code in hidden:
            continue
        stored = a.stored_file
        with stored.working_file.open("rb") as fh:
            data = fh.read()
        name = _safe(a.display_name)
        if not name.lower().endswith(stored.working_extension.lower()):
            name += stored.working_extension
        files.append((f"مدارک/{name}", data))
        listing.append({"file": name, "item": a.case_document.item.title, "page": a.page_number,
                        "status": a.case_document.get_status_display()})
    summary = {
        "exported_at": timezone.now().isoformat(),
        "case": {"number": case.number, "tracking_code": case.tracking_code, "status": case.status_title,
                 "service": case.service.title, "created_at": case.created_at.isoformat(), "is_open": case.is_open},
        "customer": {"first_name_fa": customer.first_name_fa, "last_name_fa": customer.last_name_fa,
                     "first_name_en": customer.first_name_en, "last_name_en": customer.last_name_en,
                     "national_id": customer.national_id, "phone_mobile": customer.phone_mobile,
                     "phone_home": customer.phone_home, "email": customer.email},
        "documents": listing,
    }
    form_name, form_bytes, form_info = _form_part(membership, case)
    summary["form001"] = form_info
    if form_bytes:
        files.append((form_name, form_bytes))
    from dastyar.fulfilment.models import DeficiencyLetter, MikhakRegistration, Shipment

    reg = MikhakRegistration.objects.filter(case=case).select_related("receipt").first()
    if reg is not None:
        stored = reg.receipt
        with stored.working_file.open("rb") as fh:
            files.append((f"رسید میخک{stored.working_extension}", fh.read()))
        summary["mikhak"] = {"tracking_code": reg.tracking_code, "registered_on": reg.registered_on.isoformat()}
    summary["shipments"] = [{"kind": s.get_kind_display(), "shipped_on": s.shipped_on.isoformat(), "ups_tracking": s.tracking_number,
                             "voided": s.voided_at is not None} for s in Shipment.objects.filter(case=case)]
    summary["deficiency_letters"] = [{"kind": l.get_kind_display(), "received_on": l.received_on.isoformat(), "note": l.note}
                                     for l in DeficiencyLetter.objects.filter(case=case)]
    if scope_for(membership, Permission.VIEW_FINANCE) is not None:
        summary["finance"] = {
            "entries": [{"kind": e.get_kind_display(), "amount": str(e.amount), "currency": e.currency, "voided": e.voided_at is not None}
                        for e in case.finance_entries.all()],
            "payments": [{"amount": str(p.amount), "currency": p.currency, "method": p.get_method_display(),
                          "received_by": p.get_received_by_display(), "paid_on": p.paid_on.isoformat(), "voided": p.voided_at is not None}
                         for p in case.customer_payments.all()],
        }
    files.append(("خلاصه پرونده.json", json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8")))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:  # مدارک از قبل فشرده‌اند
        for name, data in files:
            zf.writestr(name, data)
    log_action(membership, "backup.case_export", case, files=len(files))
    return case, buf.getvalue()
