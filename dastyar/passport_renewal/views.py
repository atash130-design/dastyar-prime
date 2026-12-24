"""صفحه و عملیات فرم ۰۰۱ داخل زبانه «مشخصات و فرم ۰۰۱» پرونده."""

import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from dastyar.cases import operations as cases
from dastyar.cases.operations import can_edit_case
from dastyar.core.access import Permission, scope_for
from dastyar.core.digits import to_persian
from dastyar.documents.models import DocumentAttachment
from dastyar.web.views import _content_disposition, member_required

from dastyar.documents import operations as docs
from dastyar.documents import ai_reader, passport_ocr, regions

from . import borders, form001, form001_pdf
from . import form001_ops as ops
from dastyar.officialforms import pdf as pdfkit


def _case(m, case_id):
    try:
        return cases.get_case(m, case_id)
    except PermissionDenied:
        raise Http404()


def _back(case, anchor="", request=None):
    """
    برگشت به زبانه مشخصات. مدرکی که کنار فرم باز بود (?view=) و «کل صفحه» (?page=full) حفظ می‌شود تا بعد از
    ذخیره یا تأیید، صفحه روی همان مدرک بماند و به مدرک اول برنگردد (گزارش دفتر ۲۴ دسامبر).
    """
    params = "?tab=profile"
    if request is not None:
        from urllib.parse import parse_qs, urlparse

        ref = urlparse(request.META.get("HTTP_REFERER", ""))
        if ref.path == reverse("case_detail", args=[case.pk]) and (not ref.netloc or ref.netloc == request.get_host()):
            q = parse_qs(ref.query)
            view = (q.get("view") or [""])[0]
            if view.isdigit():
                params += f"&view={view}"
            if (q.get("page") or [""])[0] == "full":
                params += "&page=full"
    return redirect(reverse("case_detail", args=[case.pk]) + params + (f"#{anchor}" if anchor else ""))


def _message_error(request, exc):
    text = " ".join(exc.messages) if isinstance(exc, ValidationError) else (str(exc) or "این عملیات مجاز نیست.")
    messages.error(request, text)


def _prefill(spec, suggestions, data, visible, display):
    """مقدار پیش‌پُر برای فیلد متنی خالی (نه انتخابی و نه مرز)؛ وگرنه None."""
    s = suggestions.get(spec.key)
    if (s is None or s["conflict"] or data.get(spec.key) or spec.choices or spec.key not in visible
            or spec.key == "last_exit_border"):
        return None
    return form001.display_value(spec.key, s["value"]) if display else s["value"]


def _reader_context(request, membership, case, viewer, data):
    """دکمه «خواندن گذرنامه» و نتیجه آخرین خواندن؛ فقط برای صفحه مشخصات گذرنامه و کسی که اجازه ویرایش دارد."""
    from dastyar.core import jalali
    from dastyar.documents.models import DocumentReading

    if viewer is None or viewer.case_document.item.code not in docs.READING_ITEMS or not can_edit_case(membership, case):
        return None
    last = DocumentReading.objects.filter(attachment=viewer, kind="mrz").order_by("-created_at").first()
    valid = DocumentReading.objects.filter(attachment=viewer, kind="mrz", valid=True).order_by("-created_at").first()
    info, birth_check = None, None
    if valid is not None:
        d = valid.data
        info = {"passport_number": d.get("passport_number"), "nationality": d.get("nationality"),
                "expiry": d.get("expiry_date"), "birth": d.get("birth_date"), "created_at": valid.created_at,
                "total_ms": valid.total_ms, "attempts": valid.attempts, "method": valid.method}
        # تطابق تاریخ تولد: فقط بررسی، بدون تغییر هیچ مقدار فرم (بند ۳۹: تبدیل خودکار ممنوع است)
        parts = form001.parse_shamsi(data.get("birth_date") or "")
        if parts and d.get("birth_date") and jalali.is_valid_jalali(*parts):
            birth_check = "match" if "%04d-%02d-%02d" % jalali.jalali_to_gregorian(*parts) == d["birth_date"] else "mismatch"
    return {
        "attachment": viewer,
        "is_pdf": viewer.stored_file.is_pdf,
        "image_url": reverse("attachment_file", args=[case.pk, viewer.pk]),
        "post_url": reverse("form001_reading", args=[case.pk, viewer.pk]),
        "last": last,
        "info": info,
        "birth_check": birth_check,
        "server_printed": passport_ocr.available(),
        "ai_url": reverse("form001_ai_reading", args=[case.pk, viewer.pk]) if ai_reader.available() else "",
        "ai_source": bool(valid is not None and valid.data.get("viz_source") == "ai"),
        "csrf": request.META.get("CSRF_COOKIE") or "",
    }


def _licence_context(request, membership, case):
    """دکمه «خواندن نشانی گواهینامه» برای مدرک عکس‌دار/گواهینامه؛ فقط برای کسی که اجازه ویرایش دارد."""
    from dastyar.documents.models import DocumentReading

    if not can_edit_case(membership, case):
        return None
    att = (DocumentAttachment.objects.select_related("case_document__item", "stored_file")
           .filter(case_document__case=case, case_document__item__code__in=docs.LICENCE_ITEMS, set_aside_at__isnull=True)
           .order_by("-pk").first())
    if att is None:
        return None
    last = DocumentReading.objects.filter(attachment=att, kind="licence").order_by("-created_at").first()
    return {
        "attachment": att,
        "is_pdf": att.stored_file.is_pdf,
        "image_url": reverse("attachment_file", args=[case.pk, att.pk]),
        "post_url": reverse("form001_licence_reading", args=[case.pk, att.pk]),
        "ai_url": reverse("form001_ai_reading", args=[case.pk, att.pk]) if ai_reader.available() else "",
        "last": last,
        "info": last.data if last is not None and last.valid else None,
    }


def form001_panel(request, membership, case):
    draft = ops.get_draft(membership, case)
    data = ops.data_of(draft)
    st = ops.status(case, draft)
    suggestions = ops.available_suggestions(case, draft)
    visible = set(form001.visible_fields(data))
    sections = []
    for code, title, hint in form001.SECTIONS:
        rows = []
        for spec in form001.FIELDS:
            if spec.section != code:
                continue
            rows.append({
                "spec": spec,
                "value": form001.display_value(spec.key, data.get(spec.key, "")),
                "visible": spec.key in visible,
                "error": st["errors"].get(spec.key),
                "missing": spec.key in st["missing"],
                "blank_confirmed": spec.key in draft.confirmed_blank,
                "needs_review": spec.key in draft.needs_review,
                "suggestion": suggestions.get(spec.key),
                # پیشنهاد بدون اختلاف روی فیلد متنی خالی: پیش‌پُر نشان داده می‌شود ولی تا تأیید ذخیره نمی‌شود
                "prefill": _prefill(spec, suggestions, data, visible, display=True),
                "suggested_raw": _prefill(spec, suggestions, data, visible, display=False),
            })
        sections.append({"code": code, "title": title, "hint": hint, "rows": rows})
    # مدرک کنار فرم (بند ۷۱)
    attachments = list(
        DocumentAttachment.objects.filter(case_document__case=case, set_aside_at__isnull=True)
        .select_related("case_document__item", "stored_file").order_by("case_document__item__order", "page_number")
    )
    viewer = None
    view_id = request.GET.get("view")
    if view_id and view_id.isdigit():
        viewer = next((a for a in attachments if a.pk == int(view_id)), None)
    if viewer is None and attachments:
        viewer = attachments[0]
    # تصویر گذرنامه کنار فیلدها: فقط بلوک اطلاعات (cto-answers-10)
    # «کل صفحه» (?page=full): تصویر کامل کنار فرم، با کشیدن بالا و پایین؛ پیش‌فرض همان بلوک اطلاعات است
    info_region, info_default, full_page, has_info_block = None, False, request.GET.get("page") == "full", False
    if viewer is not None and viewer.case_document.item.code in form001.INFO_BLOCK_ITEMS:
        has_info_block = True
        if not full_page:
            info_default = not viewer.focus_region
            info_region = viewer.focus_region or form001.DEFAULT_INFO_REGION
    labels = {f.key: f.label for f in form001.FIELDS}
    return "passport_renewal/form001.html", {
        "f1": {
            "draft": draft,
            "sections": sections,
            "status": st,
            "labels": labels,
            "missing_labels": [labels[k] for k in st["missing"]],
            "review_labels": [labels[k] for k in st["needs_review"]],
            "blank_labels": [labels[k] for k in st["blank_confirmed"]],
            "has_suggestions": any(not s["conflict"] for s in suggestions.values()),
            "pending_suggestions": sum(1 for s in suggestions.values() if not s["conflict"]),
            "borders": borders.GROUPED,
            "border_other": borders.OTHER,
            "image_choices": ops.residence_image_choices(case),
            "residence_auto": ops.effective_residence_image(draft)[0] if ops.effective_residence_image(draft)[1] else None,
            "attachments": attachments,
            "viewer": viewer,
            "reader": _reader_context(request, membership, case, viewer, data),
            "licence": _licence_context(request, membership, case),
            "info_region": info_region,
            "info_region_default": info_default,
            "full_page": full_page and has_info_block,
            "has_info_block": has_info_block,
            "info_region_json": json.dumps(info_region) if info_region else "",
            "versions": ops.versions(membership, case),
            "crops": ops.Form001Draft._meta.get_field("residence_image_crop").choices,
            "can_edit": can_edit_case(membership, case),
            "can_approve": scope_for(membership, Permission.APPROVE_DATA) is not None,
            "template_label": form001.DEFINITION.template_label,
        }
    }


@require_POST
@member_required
def save(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    submitted = {k: request.POST[k] for k in form001.FIELD_KEYS if k in request.POST}
    # مقدار پیشنهادی که صاحب کار دست نزده، تأییدنشده است و ذخیره نمی‌شود (cto-answers-9)
    suggested = {k[len("suggested__"):]: v for k, v in request.POST.items() if k.startswith("suggested__")}
    try:
        submitted, skipped = ops.filter_unconfirmed(m, case, submitted, suggested)
        _, errors = ops.save_draft(m, case, submitted)
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        if errors:
            messages.warning(request, "پیش‌نویس ذخیره شد، ولی چند فیلد نیاز به اصلاح دارد.")
        else:
            messages.success(request, "پیش‌نویس فرم ذخیره شد.")
        if skipped:
            messages.warning(
                request,
                f"{to_persian(len(skipped))} مقدار پیشنهادی هنوز تأیید نشده و ذخیره نشد؛ "
                "با «تأیید» کنار هر فیلد یا «تأیید همه پیشنهادها» ذخیره می‌شود، یا مقدار را اصلاح کنید.",
            )
    return _back(case, "form001", request)


@require_POST
@member_required
def accept(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    keys = request.POST.getlist("key")
    if request.POST.get("all"):
        keys = [k for k, s in ops.suggestions(m, case).items() if not s["conflict"] and not s.get("explicit_only")]
    try:
        ops.accept_suggestions(m, case, keys)
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(request, "پیشنهاد اعمال شد. مقادیری که علامت «نیازمند تأیید» دارند باید جداگانه تأیید شوند.")
    return _back(case, "form001", request)


@require_POST
@member_required
def dismiss(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    try:
        ops.dismiss_suggestion(m, case, request.POST.get("key", ""))
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(request, "پیشنهاد رد شد؛ فیلد خالی می‌ماند.")
    return _back(case, "form001", request)


@require_POST
@member_required
def accept_reading(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    try:
        ops.accept_reading_values(m, case, request.POST.getlist("key"))
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(request, "مقدار خواندن گذرنامه اعمال شد؛ تأیید جداگانه مسئول دفتر لازم است.")
    return _back(case, "form001", request)


@require_POST
@member_required
def review(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    try:
        ops.confirm_review(m, case, request.POST.get("key", ""))
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(request, "مقدار تأیید شد.")
    return _back(case, "form001", request)


@require_POST
@member_required
def blank(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    try:
        ops.set_confirmed_blank(m, case, request.POST.get("key", ""), request.POST.get("on") == "1")
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    return _back(case, "form001", request)


@require_POST
@member_required
def image(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    attachment = None
    if request.POST.get("attachment"):
        attachment = get_object_or_404(DocumentAttachment, pk=request.POST["attachment"], case_document__case=case)
    try:
        ops.set_residence_image(
            m, case, attachment, omitted=request.POST.get("omit") == "1", crop=request.POST.get("crop", "full")
        )
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(request, "قاب تصویر مدرک اقامت به‌روز شد.")
    return _back(case, "form001", request)


@require_POST
@member_required
def approve(request, case_id):
    m = request.membership
    case = _case(m, case_id)
    try:
        version = ops.approve_version(m, case)
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        messages.success(
            request,
            f"نسخه {version.number} فرم ۰۰۱ تأیید و ذخیره شد. ذخیره فرم به‌تنهایی مجوز ثبت میخک نیست.",
        )
    return _back(case, "versions", request)


def _png_response(data):
    response = HttpResponse(data, content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@member_required
def preview(request, case_id):
    """پیش‌نمایش زنده پیش‌نویس در زبانه فرم. خطا به‌صورت متن روشن برگردانده می‌شود."""
    m = request.membership
    case = _case(m, case_id)
    try:
        return _png_response(ops.preview_png(m, case))
    except ValidationError as exc:
        return HttpResponse(" ".join(exc.messages), status=422, content_type="text/plain; charset=utf-8")


@member_required
def print_form(request, case_id):
    """چاپ فرم: PDF همان پیش‌نمایش رسمی؛ مقدار تأییدنشده در آن نمی‌آید. در تب باز می‌شود تا با چاپ مرورگر چاپ شود."""
    m = request.membership
    case = _case(m, case_id)
    try:
        pdf_bytes, pending = ops.print_pdf(m, case)
    except ValidationError as exc:
        return HttpResponse(" ".join(exc.messages), status=422, content_type="text/plain; charset=utf-8")
    from dastyar.core.access import log_action

    log_action(m, "form001.printed", case, pending=len(pending))
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = _content_disposition("inline", f"{case.number} - فرم 001.pdf")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _version(m, case_id, number):
    case = _case(m, case_id)
    try:
        return case, ops.version_pdf(m, case, number)
    except PermissionDenied:
        raise Http404()


@member_required
def version_pdf(request, case_id, number):
    """دانلود یا نمایش PDF ذخیره‌شده همان نسخه؛ تغییر بعدی قالب آن را عوض نمی‌کند."""
    m = request.membership
    case, version = _version(m, case_id, number)
    with version.pdf_file.open("rb") as fh:
        data = fh.read()
    response = HttpResponse(data, content_type="application/pdf")
    kind = "inline" if request.GET.get("inline") else "attachment"
    response["Content-Disposition"] = _content_disposition(kind, form001_pdf.output_filename(version.data))
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@member_required
def version_preview(request, case_id, number):
    """تصویر نسخه ذخیره‌شده؛ از خود PDF ذخیره‌شده ساخته می‌شود تا پیش‌نمایش و چاپ یکی باشند."""
    m = request.membership
    case, version = _version(m, case_id, number)
    with version.pdf_file.open("rb") as fh:
        data = fh.read()
    return _png_response(pdfkit.render_png(data, width=1100))


def _info_attachment(m, case, attachment_id):
    """مدرکی که نمای «فقط بلوک اطلاعات» دارد (صفحه مشخصات گذرنامه) و هنوز کنار گذاشته نشده."""
    try:
        docs.case_documents(m, case)  # بررسی مجوز مشاهده مدارک
    except PermissionDenied:
        raise Http404()
    attachment = get_object_or_404(
        DocumentAttachment.objects.select_related("case_document__item", "stored_file"),
        pk=attachment_id, case_document__case=case,
        case_document__item__code__in=form001.INFO_BLOCK_ITEMS, set_aside_at__isnull=True,
    )
    return attachment


@require_POST
@member_required
def licence_reading_post(request, case_id, attachment_id):
    """نتیجه خواندن گواهینامه انتاریو از مرورگر (JSON): فقط متن خام؛ تصویر به سرور نمی‌آید. سرور خودش تحلیل می‌کند."""
    m = request.membership
    case = _case(m, case_id)
    try:
        docs.case_documents(m, case)
    except PermissionDenied:
        raise Http404()
    attachment = get_object_or_404(
        DocumentAttachment.objects.select_related("case_document__item", "stored_file"),
        pk=attachment_id, case_document__case=case, case_document__item__code__in=docs.LICENCE_ITEMS,
        set_aside_at__isnull=True,
    )
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
        if not isinstance(body, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "درخواست نامعتبر است."}, status=400)
    dry_run = bool(body.get("dry_run"))
    try:
        result, reading = docs.record_licence_reading(m, attachment, body.get("text"), meta=body, dry_run=dry_run)
    except ValidationError as exc:
        return JsonResponse({"ok": False, "error": " ".join(exc.messages)}, status=422)
    except PermissionDenied as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=403)
    if reading is not None and not body.get("quiet"):
        if result.valid:
            messages.success(request, "نشانی گواهینامه خوانده شد؛ به‌عنوان پیشنهاد در فرم آمده و تا تأیید ذخیره نمی‌شود. فقط اگر هنوز معتبر و به‌روز است تأیید کنید.")
        else:
            messages.warning(request, "نشانی گواهینامه با اطمینان کافی خوانده نشد؛ فیلدها خالی ماندند. دوباره تلاش کنید یا دستی وارد کنید.")
    return JsonResponse({"ok": True, "valid": result.valid, "saved": reading is not None, "errors": result.errors})


@member_required
def info_region_image(request, case_id, attachment_id):
    """فقط ناحیه بلوک اطلاعات از تصویر گذرنامه (ناحیه ذخیره‌شده یا پیش‌فرض)."""
    m = request.membership
    case = _case(m, case_id)
    attachment = _info_attachment(m, case, attachment_id)
    region = attachment.focus_region or form001.DEFAULT_INFO_REGION
    try:
        data, _ = regions.crop_jpeg(attachment.stored_file, region)
    except ValidationError as exc:
        return HttpResponse(" ".join(exc.messages), status=422, content_type="text/plain; charset=utf-8")
    response = HttpResponse(data, content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_POST
@member_required
def info_region_set(request, case_id, attachment_id):
    m = request.membership
    case = _case(m, case_id)
    attachment = _info_attachment(m, case, attachment_id)
    try:
        if request.POST.get("reset"):
            docs.clear_focus_region(m, attachment)
            messages.success(request, "ناحیه به حالت پیش‌فرض برگشت.")
        else:
            docs.set_focus_region(m, attachment, {k: request.POST.get(k) for k in ("x", "y", "w", "h")})
            messages.success(request, "ناحیه بلوک اطلاعات ذخیره شد. تصویر کامل مدرک تغییری نکرده است.")
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    return redirect(
        reverse("case_detail", args=[case.pk]) + f"?tab=profile&view={attachment.pk}#f1-viewer"
    )


@require_POST
@member_required
def reading_post(request, case_id, attachment_id):
    """
    دریافت نتیجه خواندن MRZ از مرورگر (JSON). فقط دو ردیف متن خام؛ تصویر هرگز به سرور فرستاده نمی‌شود.
    سرور خودش اعتبارسنجی می‌کند. dry_run: فقط اعتبارسنجی، بدون ذخیره (برای تلاش‌های متوالی OCR).
    """
    m = request.membership
    case = _case(m, case_id)
    attachment = _info_attachment(m, case, attachment_id)
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
        if not isinstance(body, dict):
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "درخواست نامعتبر است."}, status=400)
    dry_run = bool(body.get("dry_run"))
    try:
        result, reading = docs.record_mrz_reading(
            m, attachment, body.get("line1"), body.get("line2"), meta=body, dry_run=dry_run,
        )
    except ValidationError as exc:
        return JsonResponse({"ok": False, "error": " ".join(exc.messages)}, status=422)
    except PermissionDenied as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=403)
    if reading is not None and not body.get("quiet"):
        if result.valid:
            messages.success(request, "گذرنامه خوانده شد؛ مقدارهای خوانده‌شده به‌عنوان پیشنهاد در فرم آمده‌اند و تا تأیید ذخیره نمی‌شوند.")
        else:
            messages.warning(request, "گذرنامه با اطمینان کافی خوانده نشد؛ فیلدها خالی ماندند. دوباره تلاش کنید یا دستی وارد کنید.")
    return JsonResponse({
        "ok": True, "valid": result.valid, "saved": reading is not None, "errors": result.errors,
        "checks": result.checks, "line1": result.line1, "line2": result.line2,
    })


@require_POST
@member_required
def ai_reading_post(request, case_id, attachment_id):
    """دکمه «خواندن با هوش مصنوعی»: فقط با کلیک صریح؛ نتیجه فقط پیشنهاد است."""
    m = request.membership
    case = _case(m, case_id)
    try:
        docs.case_documents(m, case)
    except PermissionDenied:
        raise Http404()
    attachment = get_object_or_404(
        DocumentAttachment.objects.select_related("case_document__item", "stored_file"),
        pk=attachment_id, case_document__case=case,
        case_document__item__code__in=docs.READING_ITEMS + docs.LICENCE_ITEMS, set_aside_at__isnull=True,
    )
    try:
        found, usage = docs.record_ai_reading(m, attachment)
    except (ValidationError, PermissionDenied) as exc:
        _message_error(request, exc)
    else:
        if found:
            messages.success(request, f"هوش مصنوعی {to_persian(found)} مقدار خواند؛ به‌عنوان پیشنهاد در فرم آمده و تا تأیید ذخیره نمی‌شود.")
        else:
            messages.warning(request, "هوش مصنوعی هم مقدار مطمئنی پیدا نکرد؛ فیلدها را دستی پر کنید.")
        if usage.get("birth_date_mismatch"):
            messages.warning(request, "تاریخ تولد چاپی با تاریخ ردیف ماشینی گذرنامه نمی‌خواند؛ پیشنهاد نشد. خودتان بررسی کنید.")
    return _back(case, "form001", request)
