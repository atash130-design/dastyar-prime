"""
پشتیبان کامل «دفتر من» به درخواست کاربر (چک‌لیست ۶۰): فقط اطلاعات و مدارک همان دفتر، هرگز دفتر دیگر.
محتوا: JSON همه ردیف‌های دفتر (پرونده، مشتری، مدارک، نسخه‌ها، فرم‌ها، مالی، ارسال و سابقه) + فایل‌های اصلی + MANIFEST.
(پشتیبان کل سامانه جداست و از خط فرمان توسط مدیر سامانه گرفته می‌شود.)
"""

import hashlib
import io
import json
import zipfile

from django.core.serializers import serialize
from django.utils import timezone

from dastyar.core.access import Permission, log_action, require
from dastyar.core.models import ActionLog


def _office_querysets(office):
    from dastyar.cases.models import Case, CaseAssignment, StatusApproval
    from dastyar.customers.models import Customer
    from dastyar.documents.models import (CaseDocument, CaseTemplate, DocumentAttachment, DocumentReading, DocumentTemplate,
                                          StoredFile, TemplateItem)
    from dastyar.finance.models import CaseShare, CustomerPayment, FinanceEntry, SettlementMark
    from dastyar.fulfilment.models import DeficiencyLetter, FollowUp, MikhakRegistration, Shipment
    from dastyar.officialforms.models import FormVersion
    from dastyar.passport_renewal.models import Form001Draft

    cases = Case.objects.filter(office=office)
    return [
        ("customers", Customer.objects.filter(office=office)),
        ("cases", cases),
        ("assignments", CaseAssignment.objects.filter(case__in=cases)),
        ("status_approvals", StatusApproval.objects.filter(case__in=cases)),
        ("document_templates", DocumentTemplate.objects.filter(office=office)),
        ("template_items", TemplateItem.objects.filter(template__office=office)),
        ("case_templates", CaseTemplate.objects.filter(case__in=cases)),
        ("case_documents", CaseDocument.objects.filter(case__in=cases)),
        ("stored_files", StoredFile.objects.filter(office=office)),
        ("attachments", DocumentAttachment.objects.filter(case_document__case__in=cases)),
        ("readings", DocumentReading.objects.filter(case__in=cases)),
        ("form001_drafts", Form001Draft.objects.filter(case__in=cases)),
        ("form_versions", FormVersion.objects.filter(case__in=cases)),
        ("finance_entries", FinanceEntry.objects.filter(case__in=cases)),
        ("customer_payments", CustomerPayment.objects.filter(case__in=cases)),
        ("case_shares", CaseShare.objects.filter(case__in=cases)),
        ("settlement_marks", SettlementMark.objects.filter(case__in=cases)),
        ("mikhak_registrations", MikhakRegistration.objects.filter(case__in=cases)),
        ("shipments", Shipment.objects.filter(case__in=cases)),
        ("deficiency_letters", DeficiencyLetter.objects.filter(case__in=cases)),
        ("follow_ups", FollowUp.objects.filter(case__in=cases)),
        ("action_log", ActionLog.objects.filter(office=office)),
    ]


def build_office_export(membership):
    """ZIP دفتر عضو. فقط مسئول دفتر و مدیر (دسترسی کامل به پرونده‌ها و مالی)."""
    require(membership, Permission.VIEW_FINANCE)
    office = membership.office
    buf = io.BytesIO()
    manifest = {"office": str(office.pk), "office_title": office.title, "created": timezone.now().isoformat(), "counts": {},
                "files": {}}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, qs in _office_querysets(office):
            zf.writestr(f"data/{name}.json", serialize("json", qs, ensure_ascii=False, indent=1))
            manifest["counts"][name] = qs.count()
        from dastyar.documents.models import StoredFile

        for stored in StoredFile.objects.filter(office=office):
            for label, field in (("file", stored.file), ("converted", stored.converted_file)):
                if field:
                    with field.open("rb") as fh:
                        data = fh.read()
                    rel = f"files/{stored.pk}-{label}{stored.extension if label == 'file' else '.jpg'}"
                    zf.writestr(rel, data)
                    manifest["files"][rel] = hashlib.sha256(data).hexdigest()
        zf.writestr("MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    log_action(membership, "backup.office_export", office, files=len(manifest["files"]))
    return buf.getvalue(), manifest
