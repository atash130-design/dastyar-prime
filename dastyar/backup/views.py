from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from dastyar.cases.operations import get_case
from dastyar.core.access import Permission, scope_for
from dastyar.web.views import _content_disposition, _error_text, member_required

from . import archive, case_export, office_export
from .models import ArchiveRecord, BackupRecord


def _require_finance_roles(m):
    if scope_for(m, Permission.VIEW_FINANCE) is None:
        raise PermissionDenied("این بخش برای نقش شما مجاز نیست.")


@member_required
def backup_page(request):
    m = request.membership
    _require_finance_roles(m)
    return render(request, "backup/page.html", {
        "page": "help", "title": "پشتیبان‌گیری",
        # فقط وضعیت (زمان، موفقیت، حجم) و پیام خطای بی‌خطر؛ هیچ مسیر سرور یا اطلاعات دفتر دیگر نیست
        "records": BackupRecord.objects.all()[:10],
        "archives": ArchiveRecord.objects.filter(case__office=m.office).select_related("case").order_by("-updated_at")[:15],
    })


@require_POST
@member_required
def office_export_download(request):
    m = request.membership
    _require_finance_roles(m)
    data, manifest = office_export.build_office_export(m)
    response = HttpResponse(data, content_type="application/zip")
    stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
    response["Content-Disposition"] = _content_disposition("attachment", f"پشتیبان دفتر - {stamp}.zip")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
@member_required
def archive_retry(request, case_id):
    m = request.membership
    try:
        case = get_case(m, case_id)
    except PermissionDenied:
        raise Http404()
    try:
        record = archive.retry_archive(m, case)
    except PermissionDenied as exc:
        messages.error(request, _error_text(exc))
    else:
        if record.status == ArchiveRecord.BUILT:
            messages.success(request, "بایگانی ساخته شد.")
        else:
            messages.error(request, "بایگانی باز هم ناموفق بود: " + record.error)
    return redirect(reverse("case_detail", args=[case.pk]) + "?tab=summary#fulfilment")


@member_required
def archive_file(request, case_id):
    m = request.membership
    try:
        case = get_case(m, case_id)
    except PermissionDenied:
        raise Http404()
    _require_finance_roles(m)
    record = ArchiveRecord.objects.filter(case=case, status=ArchiveRecord.BUILT).first()
    if record is None:
        raise Http404()
    with record.file.open("rb") as fh:
        data = fh.read()
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = _content_disposition("attachment", f"{case.number} - بایگانی.zip")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
@member_required
def case_export_download(request, case_id):
    """ZIP نسخه پرونده برای ذخیره روی کامپیوتر دفتر."""
    m = request.membership
    try:
        case, data = case_export.build_case_export(m, case_id)
    except PermissionDenied:
        raise Http404()
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = _content_disposition("attachment", f"{case.number} - نسخه پرونده.zip")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
