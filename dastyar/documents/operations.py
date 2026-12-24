"""
عملیات مدارک. همه بررسی‌های دسترسی سمت سرور انجام می‌شود.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.dispatch import receiver
from django.utils import timezone

from dastyar.cases.operations import can_edit_case, visible_cases
from dastyar.cases.signals import case_opened
from dastyar.core.access import Permission, log_action, require
from dastyar.core.digits import to_persian
from dastyar.core.models import Role

from . import files
from .models import (
    CaseDocument,
    CaseTemplate,
    DocumentAttachment,
    DocumentStatus,
    DocumentTemplate,
    StoredFile,
    TemplateItem,
)

RECEIVED_LIKE = {DocumentStatus.RECEIVED, DocumentStatus.UNDER_REVIEW, DocumentStatus.APPROVED}


# ---------- الگوها ----------


def _require_template_manager(membership):
    # چک‌لیست ۱۲۰.۵: «مدیر یا مدیر دفتر» الگو را تغییر می‌دهد. تطبیق «مدیر دفتر» با سه نقش باز است؛
    # تا تصمیم نهایی فقط نقش «مدیر» این اختیار را دارد.
    if membership.role != Role.MANAGER:
        raise PermissionDenied("انتشار الگوی مدارک فقط برای نقش مدیر مجاز است.")


def publish_template(membership, service, items, reason=""):
    """
    انتشار نسخه جدید الگوی مدارک برای دفتر عضو.
    items: فهرست dict با code، title، required، multi_page (به ترتیب نمایش).
    نسخه‌های قبلی و پرونده‌های متصل به آن‌ها دست‌نخورده می‌مانند.
    """
    _require_template_manager(membership)
    definition = service.definition
    codes = [i["code"] for i in items]
    if not items:
        raise ValidationError("الگو باید دست‌کم یک مدرک داشته باشد.")
    if len(codes) != len(set(codes)):
        raise ValidationError("کد مدرک در الگو تکراری است.")
    for item in items:
        if item["code"] in definition.protected_documents and not item["required"]:
            raise ValidationError(f"مدرک «{item['title']}» برای این خدمت اجباری است و اختیاری نمی‌شود.")
    missing = definition.protected_documents - set(codes)
    if missing:
        raise ValidationError("مدارک اجباری این خدمت باید در الگو باشند: " + "، ".join(sorted(missing)))

    with transaction.atomic():
        existing = DocumentTemplate.objects.select_for_update().filter(office=membership.office, service=service)
        last = existing.aggregate(v=Max("version"))["v"] or 0
        existing.filter(is_current=True).update(is_current=False)
        template = DocumentTemplate.objects.create(
            office=membership.office,
            service=service,
            version=last + 1,
            reason=reason,
            published_by=membership.user,
        )
        TemplateItem.objects.bulk_create(
            TemplateItem(
                template=template,
                code=i["code"],
                title=i["title"],
                is_required=bool(i["required"]),
                multi_page=bool(i.get("multi_page", False)),
                order=n,
            )
            for n, i in enumerate(items, start=1)
        )
        log_action(membership, "documents.template_published", template, version=template.version)
    return template


def publish_suggested_template(membership, service, reason="نسخه اولیه از الگوی پیشنهادی خدمت"):
    return publish_template(membership, service, list(service.definition.suggested_documents), reason)


def current_template(office, service):
    return DocumentTemplate.objects.filter(office=office, service=service, is_current=True).first()


@receiver(case_opened)
def _attach_template_on_case_open(sender, case, membership, **kwargs):
    template = current_template(case.office, case.service)
    if template is None:
        # تراکنش تشکیل پرونده برگردانده می‌شود؛ پرونده بدون الگو ساخته نمی‌شود.
        raise ValidationError("برای این خدمت در این دفتر هنوز الگوی مدارک منتشر نشده است.")
    CaseTemplate.objects.create(case=case, template=template)
    CaseDocument.objects.bulk_create(CaseDocument(case=case, item=item) for item in template.items.all())


# ---------- دسترسی ----------


def _require_view(membership, case):
    require(membership, Permission.VIEW_DOCUMENTS)
    if not visible_cases(membership).filter(pk=case.pk).exists():
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def _require_edit(membership, case):
    if not can_edit_case(membership, case):
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def hidden_codes(case):
    hook = case.service.definition.hidden_documents
    return set(hook(case)) if hook else set()


def case_documents(membership, case):
    _require_view(membership, case)
    qs = case.documents.select_related("item").prefetch_related("attachments")
    hidden = hidden_codes(case)
    return qs.exclude(item__code__in=hidden) if hidden else qs


def _require_visible_item(case_document):
    if case_document.item.code in hidden_codes(case_document.case):
        raise PermissionDenied("این مدرک برای این متقاضی کاربرد ندارد.")


# ---------- نام‌گذاری ----------


def _display_name(customer, item, short_id, extension, page_number):
    date = timezone.localdate().isoformat()
    name = f"{customer.first_name_fa} {customer.last_name_fa} - {item.title} - {date} - {short_id}"
    if item.multi_page:
        name += f" - صفحه {page_number}"
    return name + extension


def _create_stored_file(membership, customer, uploaded):
    extension, content_type, size, sha256 = files.inspect_upload(uploaded)
    # HEIC را مرورگر نشان نمی‌دهد: نسخه JPG ساخته می‌شود و اصل HEIC دست‌نخورده می‌ماند.
    converted = files.heic_to_jpeg(uploaded) if content_type == "image/heic" else None
    for _ in range(10):
        stored = StoredFile(
            office=membership.office,
            customer=customer,
            extension=extension,
            content_type=content_type,
            size=size,
            sha256=sha256,
            original_name=(getattr(uploaded, "name", "") or "")[:255],
            short_id=files.new_short_id(),
            uploaded_by=membership.user,
        )
        try:
            with transaction.atomic():
                stored.file.save("upload", uploaded, save=False)
                if converted is not None:
                    stored.converted_file.save("converted", converted, save=False)
                stored.save()
            return stored
        except IntegrityError:
            stored.file.delete(save=False)
            if stored.converted_file:
                stored.converted_file.delete(save=False)
            continue
    raise ValidationError("ساخت شناسه یکتای فایل ممکن نشد؛ دوباره تلاش کنید.")


def store_file(membership, case, uploaded):
    """ذخیره فایل کمکی پرونده (رسید میخک، نامه رفع نقص) با همان بررسی نوع، حجم و نام یکتای مدارک."""
    _require_edit(membership, case)
    return _create_stored_file(membership, case.customer, uploaded)


def _next_page(case_document):
    last = case_document.attachments.filter(set_aside_at__isnull=True).aggregate(p=Max("page_number"))["p"]
    return (last or 0) + 1


def _mark_received(membership, case_document):
    if case_document.status in (DocumentStatus.NOT_RECEIVED, DocumentStatus.NEEDS_REPLACEMENT):
        _set_status(membership, case_document, DocumentStatus.RECEIVED)


def _attach(membership, case_document, stored, page_number):
    item = case_document.item
    if not item.multi_page:
        page_number = 1
    elif page_number is None:
        page_number = _next_page(case_document)
    attachment = DocumentAttachment.objects.create(
        case_document=case_document,
        stored_file=stored,
        page_number=page_number,
        display_name=_display_name(
            case_document.case.customer, item, stored.short_id, stored.working_extension, page_number
        ),
        attached_by=membership.user,
    )
    _mark_received(membership, case_document)
    return attachment


# ---------- افزودن، استفاده مجدد، کنارگذاری ----------


def upload_document(membership, case_document, uploaded, page_number=None):
    case = case_document.case
    _require_edit(membership, case)
    _require_visible_item(case_document)
    with transaction.atomic():
        stored = _create_stored_file(membership, case.customer, uploaded)
        attachment = _attach(membership, case_document, stored, page_number)
        log_action(
            membership, "documents.uploaded", case,
            item=case_document.item.code, file=str(stored.pk), page=attachment.page_number,
        )
    return attachment


def reusable_files(membership, case):
    """فایل‌های موجود در پوشه همان مشتری، برای استفاده مجدد بدون کپی."""
    _require_edit(membership, case)
    return StoredFile.objects.filter(office=case.office, customer=case.customer)


def reuse_file(membership, case_document, stored_file, page_number=None):
    case = case_document.case
    _require_edit(membership, case)
    _require_visible_item(case_document)
    if stored_file.office_id != case.office_id or stored_file.customer_id != case.customer_id:
        raise PermissionDenied("فایل متعلق به پوشه این مشتری نیست.")
    with transaction.atomic():
        attachment = _attach(membership, case_document, stored_file, page_number)
        log_action(membership, "documents.reused", case, item=case_document.item.code, file=str(stored_file.pk))
    return attachment


def set_aside(membership, attachment):
    case_document = attachment.case_document
    _require_edit(membership, case_document.case)
    if not attachment.is_active:
        return attachment
    with transaction.atomic():
        attachment.set_aside_at = timezone.now()
        attachment.set_aside_by = membership.user
        attachment.save(update_fields=["set_aside_at", "set_aside_by"])
        if not case_document.attachments.filter(set_aside_at__isnull=True).exists() and (
            case_document.status in RECEIVED_LIKE
        ):
            _set_status(membership, case_document, DocumentStatus.NOT_RECEIVED)
        log_action(membership, "documents.set_aside", case_document.case, attachment=attachment.pk)
    return attachment


def restore(membership, attachment):
    case_document = attachment.case_document
    _require_edit(membership, case_document.case)
    if attachment.is_active:
        return attachment
    with transaction.atomic():
        attachment.set_aside_at = None
        attachment.set_aside_by = None
        # تأیید صفحه پس از بازگرداندن دوباره لازم است.
        attachment.page_approved_at = None
        attachment.page_approved_by = None
        attachment.save(update_fields=["set_aside_at", "set_aside_by", "page_approved_at", "page_approved_by"])
        _mark_received(membership, case_document)
        log_action(membership, "documents.restored", case_document.case, attachment=attachment.pk)
    return attachment


# ---------- ناحیه متمرکز تصویر ----------


def set_focus_region(membership, attachment, region):
    """ذخیره ناحیه نمای متمرکز (مثلاً بلوک اطلاعات گذرنامه). فقط نما؛ فایل اصلی عوض نمی‌شود."""
    from .regions import normalize_region

    case = attachment.case_document.case
    _require_edit(membership, case)
    attachment.focus_region = normalize_region(region)
    attachment.save(update_fields=["focus_region"])
    log_action(membership, "documents.focus_region_set", case, attachment=attachment.pk)
    return attachment


def clear_focus_region(membership, attachment):
    """بازنشانی به ناحیه پیش‌فرض."""
    case = attachment.case_document.case
    _require_edit(membership, case)
    if attachment.focus_region is not None:
        attachment.focus_region = None
        attachment.save(update_fields=["focus_region"])
        log_action(membership, "documents.focus_region_cleared", case, attachment=attachment.pk)
    return attachment


# ---------- خواندن محلی مدرک (MRZ) ----------

READING_ITEMS = ("passport_bio_page",)
LICENCE_ITEMS = ("photo_id",)
_MAX_LINE = 200
_MAX_MS = 3_600_000


def _bounded_int(value, hi=_MAX_MS):
    try:
        v = int(float(value))
    except (TypeError, ValueError):
        return None
    return v if 0 <= v <= hi else None


def record_mrz_reading(membership, attachment, line1, line2, meta=None, dry_run=False):
    """
    خروجی OCR مرورگر را می‌گیرد، خودش با رقم‌های کنترل اعتبارسنجی می‌کند و (اگر dry_run نباشد) ذخیره می‌کند.
    به هیچ مقدار تحلیل‌شده سمت مرورگر اعتماد نمی‌شود؛ فقط دو ردیف متن خام.
    """
    from . import mrz
    from .models import DocumentReading

    case = attachment.case_document.case
    _require_edit(membership, case)
    if attachment.case_document.item.code not in READING_ITEMS or not attachment.is_active:
        raise PermissionDenied("این مدرک خواندن MRZ ندارد.")
    line1, line2 = (line1 or "")[:_MAX_LINE], (line2 or "")[:_MAX_LINE]
    if not line1.strip() or not line2.strip():
        raise ValidationError("دو ردیف MRZ لازم است.")
    result = mrz.parse_td3(line1, line2)
    if dry_run:
        return result, None
    meta = meta or {}
    method = meta.get("method") if meta.get("method") in (DocumentReading.METHOD_OCR, DocumentReading.METHOD_PDF_TEXT) \
        else DocumentReading.METHOD_OCR
    try:
        confidence = float(meta["confidence"]) if meta.get("confidence") not in (None, "") else None
        confidence = confidence if confidence is None or 0 <= confidence <= 100 else None
    except (TypeError, ValueError):
        confidence = None
    try:
        attempts = max(1, min(int(meta.get("attempts") or 1), 50))
    except (TypeError, ValueError):
        attempts = 1
    data = result.to_dict()
    # متن چاپی بالای MRZ (اختیاری): فقط با خواندن معتبر MRZ تحلیل می‌شود و فقط مقدارهای پذیرفته‌شده ذخیره می‌شوند، نه متن خام
    viz_latin = meta.get("viz_latin")
    viz_persian = meta.get("viz_persian")
    viz_source = "browser"
    if result.valid:
        # تصمیم ۱۴ دسامبر: متن چاپی روی سرور خوانده می‌شود؛ متن مرورگر فقط وقتی به کار می‌رود که سرور نتواند
        from . import passport_ocr

        server = passport_ocr.read_printed(attachment.stored_file)
        if server is not None:
            viz_latin, viz_persian, viz_source = server["viz_latin"], server["viz_persian"], "server"
    if result.valid and (isinstance(viz_latin, str) or isinstance(viz_persian, list)):
        from . import passport_viz

        persian = [t for t in (viz_persian or [])[:6] if isinstance(t, str)]
        data["viz"] = passport_viz.parse_viz(viz_latin if isinstance(viz_latin, str) else "", persian,
                                             mrz_birth_date=result.birth_date)
        data["viz_source"] = viz_source
    reading = DocumentReading.objects.create(
        case=case, attachment=attachment, kind="mrz", valid=result.valid, data=data, method=method,
        confidence=confidence, attempts=attempts, load_ms=_bounded_int(meta.get("load_ms")),
        recognize_ms=_bounded_int(meta.get("recognize_ms")), total_ms=_bounded_int(meta.get("total_ms")),
        client_info=str(meta.get("client_info") or "")[:200], created_by=membership.user,
    )
    # D2 (docs/cto-answers-14.md): خواندن معتبر که نام لاتین ثبت‌شده را عیناً تأیید می‌کند، منبع آن را «خواندن گذرنامه» می‌کند.
    # نام لاتین هرگز با نامِ متفاوت جایگزین نمی‌شود؛ اختلاف فقط به‌صورت پیشنهاد نمایش داده می‌شود.
    customer = case.customer
    if (result.valid and result.names_reliable
            and (customer.last_name_en, customer.first_name_en) == (result.surname, result.given_names)
            and customer.latin_name_source != customer.LATIN_FROM_PASSPORT_READING):
        customer.latin_name_source = customer.LATIN_FROM_PASSPORT_READING
        customer.save(update_fields=["latin_name_source"])
    # در سابقه فقط نتیجه ثبت می‌شود، نه متن MRZ
    log_action(membership, "documents.mrz_read", case, attachment=attachment.pk, valid=result.valid, method=method,
               total_ms=reading.total_ms)
    return result, reading


def record_licence_reading(membership, attachment, text, meta=None, dry_run=False):
    """
    متن خام خوانده‌شده از گواهینامه انتاریو در مرورگر؛ سرور خودش تحلیل می‌کند. فقط مقدارهای تحلیل‌شده ذخیره
    می‌شوند (نه متن خام). نتیجه فقط پیشنهاد است و استفاده از نشانی نیاز به تأیید معتبر و به‌روز بودن دارد (چک‌لیست ۷۰).
    """
    from . import licence
    from .models import DocumentReading

    case = attachment.case_document.case
    _require_edit(membership, case)
    if attachment.case_document.item.code not in LICENCE_ITEMS or not attachment.is_active:
        raise PermissionDenied("این مدرک خواندن نشانی ندارد.")
    text = (text or "")[:6000]
    if not text.strip():
        raise ValidationError("متنی خوانده نشد.")
    result = licence.parse_licence_text(text)
    if dry_run:
        return result, None
    # چند خواندن جداگانه روی سرور؛ برای هر فیلد مقداری که بیشتر خواندن‌ها روی آن توافق دارند (آزمون دفتر ۲۴ دسامبر)
    from . import passport_ocr

    server_texts = passport_ocr.read_licence(attachment.stored_file)
    if server_texts:
        result = licence.vote([result] + [licence.parse_licence_text(t) for t in server_texts if t.strip()])
    meta = meta or {}
    method = meta.get("method") if meta.get("method") in (DocumentReading.METHOD_OCR, DocumentReading.METHOD_PDF_TEXT) \
        else DocumentReading.METHOD_OCR
    try:
        attempts = max(1, min(int(meta.get("attempts") or 1), 50))
    except (TypeError, ValueError):
        attempts = 1
    reading = DocumentReading.objects.create(
        case=case, attachment=attachment, kind="licence", valid=result.valid, data=result.to_dict(), method=method,
        attempts=attempts, load_ms=_bounded_int(meta.get("load_ms")), recognize_ms=_bounded_int(meta.get("recognize_ms")),
        total_ms=_bounded_int(meta.get("total_ms")), client_info=str(meta.get("client_info") or "")[:200],
        created_by=membership.user,
    )
    log_action(membership, "documents.licence_read", case, attachment=attachment.pk, valid=result.valid, method=method,
               total_ms=reading.total_ms)
    return result, reading


def latest_valid_licence_reading(case):
    from .models import DocumentReading

    return (
        DocumentReading.objects.filter(case=case, kind="licence", valid=True, attachment__set_aside_at__isnull=True)
        .select_related("attachment").order_by("-created_at").first()
    )


def latest_valid_reading(case):
    """آخرین خواندن معتبر MRZ از گذرنامه‌ای که هنوز کنار گذاشته نشده."""
    from .models import DocumentReading

    return (
        DocumentReading.objects.filter(case=case, kind="mrz", valid=True, attachment__set_aside_at__isnull=True)
        .select_related("attachment").order_by("-created_at").first()
    )


# ---------- وضعیت و تأیید ----------


def _set_status(membership, case_document, status):
    case_document.status = status
    case_document.status_changed_by = membership.user
    case_document.status_changed_at = timezone.now()
    case_document.save(update_fields=["status", "status_changed_by", "status_changed_at"])


def approve_page(membership, attachment):
    """تأیید جداگانه هر صفحه (مثلاً هر صفحه شناسنامه) فقط توسط مسئول دفتر."""
    require(membership, Permission.APPROVE_DATA)
    case = attachment.case_document.case
    if case.office_id != membership.office_id:
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    if not attachment.is_active:
        raise ValidationError("صفحه کنارگذاشته‌شده قابل تأیید نیست.")
    attachment.page_approved_at = timezone.now()
    attachment.page_approved_by = membership.user
    attachment.save(update_fields=["page_approved_at", "page_approved_by"])
    log_action(membership, "documents.page_approved", case, attachment=attachment.pk)
    return attachment


def change_status(membership, case_document, status):
    case = case_document.case
    status = DocumentStatus(status)
    active = case_document.attachments.filter(set_aside_at__isnull=True)

    # جواب CTO دور دوم: وضعیت را مسئول پرونده عوض می‌کند؛ «تأیید شده» فقط با مسئول دفتر.
    if status == DocumentStatus.APPROVED:
        require(membership, Permission.APPROVE_DATA)
        if case.office_id != membership.office_id:
            raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    else:
        _require_edit(membership, case)

    item = case_document.item
    if status == DocumentStatus.APPROVED:
        if not active.exists():
            raise ValidationError("مدرکی بدون فایل تأیید نمی‌شود.")
        if item.multi_page and active.filter(page_approved_at__isnull=True).exists():
            raise ValidationError("همه صفحات این مدرک باید جداگانه تأیید شوند.")
    elif status == DocumentStatus.NOT_NEEDED:
        if item.is_required or item.code in case.service.definition.protected_documents:
            raise ValidationError("مدرک اجباری را نمی‌توان «لازم نیست» کرد.")
    elif status in (DocumentStatus.RECEIVED, DocumentStatus.UNDER_REVIEW):
        if not active.exists():
            raise ValidationError("برای این وضعیت باید فایل مدرک افزوده شده باشد.")

    with transaction.atomic():
        previous = case_document.status
        _set_status(membership, case_document, status)
        log_action(membership, "documents.status_changed", case, item=item.code, from_status=previous, to_status=status)
    return case_document


# ---------- شمارنده و درخواست مدارک ناقص ----------


def completion(case):
    """
    شمارش بر اساس اقلام اجباری نسخه الگوی همان پرونده؛ دریافت و تأیید جدا شمرده می‌شوند.
    فرمول نهایی شمارنده هنوز باز است (چک‌لیست ۱۲۰.۴).
    """
    docs = list(case.documents.select_related("item"))
    required = [d for d in docs if d.item.is_required]
    return {
        "total_required": len(required),
        "received_required": sum(d.status in RECEIVED_LIKE for d in required),
        "approved_required": sum(d.status == DocumentStatus.APPROVED for d in required),
        "missing": [d.item.title for d in required if d.status not in RECEIVED_LIKE],
    }


def missing_documents_text(membership, case):
    """متن «کپی درخواست مدارک ناقص» برای واتس‌اپ یا ایمیل."""
    _require_view(membership, case)
    missing = completion(case)["missing"]
    if not missing:
        return "همه مدارک اجباری دریافت شده است."
    lines = ["لطفاً مدارک زیر را ارسال کنید:"]
    lines += [f"{to_persian(n)}. {title}" for n, title in enumerate(missing, start=1)]
    return "\n".join(lines)



def record_ai_reading(membership, attachment):
    """
    خواندن با هوش مصنوعی به درخواست صریح مسئول دفتر (ai_reader). گذرنامه: فقط بعد از خواندن معتبر MRZ؛ مقدارهای
    پذیرفته‌شده روی خواندن قبلی اضافه می‌شوند و یک خواندن تازه ثبت می‌شود. گواهینامه: یک خواندن تازه نشانی.
    خروجی: (تعداد مقدارهای پذیرفته‌شده، مصرف). هیچ چیز بدون تأیید در فرم ذخیره نمی‌شود.
    """
    import datetime

    from . import ai_reader
    from .models import DocumentReading

    case = attachment.case_document.case
    _require_edit(membership, case)
    code = attachment.case_document.item.code
    if not attachment.is_active or code not in READING_ITEMS + LICENCE_ITEMS:
        raise PermissionDenied("این مدرک خواندن با هوش مصنوعی ندارد.")
    if not ai_reader.available():
        raise ValidationError("خواندن با هوش مصنوعی روی این سرور روشن نیست.")
    if code in READING_ITEMS:
        base = (DocumentReading.objects.filter(attachment=attachment, kind="mrz", valid=True)
                .order_by("-created_at").first())
        if base is None:
            raise ValidationError("اول «خواندن گذرنامه» را بزنید؛ خواندن با هوش مصنوعی بعد از خواندن ردیف ماشینی است.")
        birth = base.data.get("birth_date")
        birth = datetime.date.fromisoformat(birth) if birth else None
        try:
            values, usage = ai_reader.read_passport(attachment.stored_file, birth)
        except ai_reader.AiReadingError as exc:
            raise ValidationError(str(exc))
        data = dict(base.data)
        data["viz"] = {**(base.data.get("viz") or {}), **values}
        data["viz_source"] = "ai"
        DocumentReading.objects.create(
            case=case, attachment=attachment, kind="mrz", valid=True, data=data, method=base.method,
            attempts=1, client_info="ai:" + usage["model"][:60], created_by=membership.user,
        )
        found = len(values)
    else:
        try:
            result, usage = ai_reader.read_licence(attachment.stored_file)
        except ai_reader.AiReadingError as exc:
            raise ValidationError(str(exc))
        data = result.to_dict()
        data["source"] = "ai"
        DocumentReading.objects.create(
            case=case, attachment=attachment, kind="licence", valid=result.valid, data=data,
            method=DocumentReading.METHOD_OCR, attempts=1, client_info="ai:" + usage["model"][:60],
            created_by=membership.user,
        )
        found = sum(1 for k in ("address", "city", "postal") if getattr(result, k)) if result.valid else 0
    log_action(membership, "documents.ai_read", case, attachment=attachment.pk, kind=code, found=found,
               model=usage["model"], input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"])
    return found, usage
