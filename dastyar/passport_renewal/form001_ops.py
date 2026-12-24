"""
گردش کار فرم ۰۰۱ (بند ۳۵): آماده‌سازی و پیشنهاد ← بررسی (پیش‌نمایش در قدم ۶) ← تأیید و ذخیره نسخه.

- ذخیره پیش‌نویس فقط فیلدهای فرستاده‌شده را تغییر می‌دهد؛ اصلاح یک فیلد بقیه را پاک نمی‌کند.
- ویرایش پیش‌نویس: هر کسی که اجازه ویرایش پرونده را دارد.
- تأیید خالی‌ماندن، تأیید پیشنهادهای نیازمند بررسی و ذخیره نسخه نهایی: فقط مسئول دفتر.
"""

import hashlib

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max

from dastyar.cases.operations import can_edit_case, visible_cases
from dastyar.core.access import Permission, log_action, require
from dastyar.core.models import Membership
from dastyar.documents import preview as doc_preview
from dastyar.documents.models import DocumentAttachment
from dastyar.officialforms import pdf as pdfkit
from dastyar.officialforms.models import FormVersion

from . import borders, form001, form001_pdf
from .models import Form001Draft, PERMANENT_TYPES

RESIDENCE_IMAGE_ITEMS = ("residence",)


def _require_view(membership, case):
    require(membership, Permission.VIEW_CASES)
    if not visible_cases(membership).filter(pk=case.pk).exists():
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def _require_edit(membership, case):
    if not can_edit_case(membership, case):
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def _require_approver(membership, case):
    require(membership, Permission.APPROVE_DATA)
    if case.office_id != membership.office_id:
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def data_of(draft):
    return {k: getattr(draft, k) or "" for k in form001.FIELD_KEYS}


def get_draft(membership, case):
    _require_view(membership, case)
    draft, _ = Form001Draft.objects.get_or_create(case=case)
    return draft


def residence_image_choices(case):
    return DocumentAttachment.objects.filter(
        case_document__case=case,
        case_document__item__code__in=RESIDENCE_IMAGE_ITEMS,
        set_aside_at__isnull=True,
    ).select_related("stored_file")


def effective_residence_image(draft):
    """
    تصویر قاب مدرک اقامت: تصویری که انتخاب شده؛ اگر هنوز چیزی انتخاب نشده و خالی‌ماندن قاب هم تأیید نشده، اولین مدرک
    اقامت فعال پرونده خودکار در قاب می‌آید (مثل نسخه اول دفتر). خروجی: (پیوست یا None، خودکار؟).
    """
    if draft.residence_image_id:
        return draft.residence_image, False
    if draft.residence_image_omitted:
        return None, False
    first = residence_image_choices(draft.case).order_by("case_document__item__order", "page_number", "pk").first()
    return first, first is not None


def save_draft(membership, case, submitted):
    """فقط کلیدهای موجود در submitted تغییر می‌کنند. خروجی: (پیش‌نویس، خطاها)."""
    _require_edit(membership, case)
    with transaction.atomic():
        draft = Form001Draft.objects.select_for_update().get_or_create(case=case)[0]
        changed = []
        for key in form001.FIELD_KEYS:
            if key not in submitted:
                continue
            new = form001.normalize(key, submitted[key])
            if key == "parent_declarant_name" and len(new) > 120:
                raise ValidationError("نام کامل والد نمی‌تواند بیش از ۱۲۰ حرف باشد.")
            if getattr(draft, key) != new:
                setattr(draft, key, new)
                changed.append(key)
        if changed:
            # فیلدی که کاربر خودش نوشت دیگر «پیشنهاد نیازمند بررسی» نیست.
            draft.needs_review = [k for k in draft.needs_review if k not in changed]
            # فیلد پرشده دیگر «خالی تأییدشده» نیست.
            draft.confirmed_blank = [k for k in draft.confirmed_blank if not getattr(draft, k)]
            draft.updated_by = membership.user
            draft.save()
            log_action(membership, "form001.draft_saved", case, fields=sorted(changed))
    return draft, form001.validate(data_of(draft))


def available_suggestions(case, draft):
    """
    پیشنهادهای فعلی بدون پیشنهادهای ردشده (همان مقدار). هیچ‌کدام ذخیره نشده‌اند:
    تا صاحب کار تأیید نکند در پیش‌نویس نیستند و روی فرم چاپ نمی‌شوند.
    """
    dismissed = draft.dismissed or {}
    return {
        key: s for key, s in form001.suggest(case, data_of(draft)).items()
        if dismissed.get(key) != s["value"]
    }


def suggestions(membership, case):
    draft = get_draft(membership, case)
    return available_suggestions(case, draft)


def filter_unconfirmed(membership, case, submitted, suggested):
    """
    فیلد پیشنهادی که صاحب کار دست نزده (همان مقدار پیشنهاد) تأیید نشده است و ذخیره نمی‌شود؛
    اگر مقدار را اصلاح کرده باشد، همان مقدار اصلاح‌شده خودش ذخیره می‌شود.
    خروجی: (submitted بدون پیشنهادهای تأییدنشده، فهرست فیلدهای تأییدنشده).
    """
    draft = get_draft(membership, case)
    clean, skipped = dict(submitted), []
    for key, suggested_value in suggested.items():
        if key not in clean or getattr(draft, key, ""):
            continue
        if form001.normalize(key, clean[key]) == form001.normalize(key, suggested_value):
            clean.pop(key)
            skipped.append(key)
    return clean, skipped


def dismiss_suggestion(membership, case, key):
    """رد پیشنهاد: همان مقدار دوباره پیشنهاد نمی‌شود؛ اگر منبع عوض شود دوباره پیشنهاد می‌شود."""
    _require_edit(membership, case)
    if key not in form001.FIELD_KEYS:
        raise ValidationError("فیلد نامعتبر است.")
    with transaction.atomic():
        draft = Form001Draft.objects.select_for_update().get_or_create(case=case)[0]
        s = form001.suggest(case, data_of(draft)).get(key)
        if s:
            draft.dismissed = {**(draft.dismissed or {}), key: s["value"]}
            draft.save(update_fields=["dismissed", "updated_at"])
            log_action(membership, "form001.suggestion_dismissed", case, field=key)
    return draft


def accept_suggestions(membership, case, keys):
    """پذیرش پیشنهادهای انتخاب‌شده. پیشنهاد مغایر فقط با انتخاب صریح همان فیلد اعمال می‌شود."""
    _require_edit(membership, case)
    with transaction.atomic():
        draft = Form001Draft.objects.select_for_update().get_or_create(case=case)[0]
        available = available_suggestions(case, draft)
        applied = []
        for key in keys:
            s = available.get(key)
            if not s:
                continue
            setattr(draft, key, s["value"])
            applied.append(key)
            if s["needs_review"] and key not in draft.needs_review:
                draft.needs_review = draft.needs_review + [key]
        if applied:
            draft.confirmed_blank = [k for k in draft.confirmed_blank if k not in applied]
            draft.updated_by = membership.user
            draft.save()
            log_action(membership, "form001.suggestions_accepted", case, fields=sorted(applied))
    return draft


def accept_reading_values(membership, case, keys):
    """تأیید مقدار خواندن گذرنامه، وقتی با مقدار دیگر (مثلاً نام واردشده) فرق دارد. جایگزینی با انتخاب صریح."""
    _require_edit(membership, case)
    with transaction.atomic():
        draft = Form001Draft.objects.select_for_update().get_or_create(case=case)[0]
        values = form001.all_reading_values(case)
        applied = []
        for key in keys:
            if key in values:
                setattr(draft, key, values[key])
                applied.append(key)
        if applied:
            # مقدار جایگزین‌شده باید جداگانه توسط مسئول دفتر تأیید شود (مثل بقیه مقدارهای مغایر)
            draft.needs_review = draft.needs_review + [k for k in applied if k not in draft.needs_review]
            draft.confirmed_blank = [k for k in draft.confirmed_blank if k not in applied]
            draft.updated_by = membership.user
            draft.save()
            log_action(membership, "form001.reading_accepted", case, fields=sorted(applied))
    return draft


def confirm_review(membership, case, key):
    """تأیید جداگانه مقدار پیشنهادی (مثل محل صدور یا مرز پیش‌فرض) توسط مسئول دفتر."""
    _require_approver(membership, case)
    draft = Form001Draft.objects.get(case=case)
    if key in draft.needs_review:
        draft.needs_review = [k for k in draft.needs_review if k != key]
        draft.save(update_fields=["needs_review", "updated_at"])
        log_action(membership, "form001.value_confirmed", case, field=key)
    return draft


def set_confirmed_blank(membership, case, key, confirmed):
    """تأیید صریح خالی‌ماندن یک فیلد اجباری (بند ۳۸). خالی‌ماندن تأییدشده معادل تکمیل نیست."""
    _require_approver(membership, case)
    if key not in form001.FIELD_KEYS:
        raise ValidationError("فیلد نامعتبر است.")
    if confirmed and key in {"birth_date", "parent_declarant_name"}:
        raise ValidationError("برای تعیین نام اظهارکننده نمی‌توان این فیلد را خالی تأیید کرد.")
    draft = Form001Draft.objects.get_or_create(case=case)[0]
    if confirmed:
        if getattr(draft, key):
            raise ValidationError("این فیلد مقدار دارد؛ خالی‌ماندن آن معنا ندارد.")
        if key not in draft.confirmed_blank:
            draft.confirmed_blank = draft.confirmed_blank + [key]
    else:
        draft.confirmed_blank = [k for k in draft.confirmed_blank if k != key]
    draft.save(update_fields=["confirmed_blank", "updated_at"])
    log_action(membership, "form001.blank_confirmed" if confirmed else "form001.blank_unconfirmed", case, field=key)
    return draft


def set_residence_image(membership, case, attachment=None, omitted=False, crop="full"):
    """تصویر قاب سمت چپ (بند ۴۴). خالی‌ماندن قاب فقط با تأیید صریح مسئول دفتر."""
    if omitted:
        _require_approver(membership, case)
    else:
        _require_edit(membership, case)
    if attachment is not None and not residence_image_choices(case).filter(pk=attachment.pk).exists():
        raise PermissionDenied("این تصویر از مدارک اقامت همین پرونده نیست.")
    draft = Form001Draft.objects.get_or_create(case=case)[0]
    if crop not in ("full", "top", "bottom"):
        raise ValidationError("بخش تصویر نامعتبر است.")
    draft.residence_image = attachment
    draft.residence_image_crop = crop
    draft.residence_image_omitted = bool(omitted) and attachment is None
    draft.updated_by = membership.user
    draft.save()
    log_action(
        membership, "form001.residence_image_set", case,
        attachment=attachment.pk if attachment else None, omitted=draft.residence_image_omitted,
    )
    return draft


def status(case, draft):
    data = data_of(draft)
    errors = form001.validate(data)
    missing = form001.required_missing(data, draft.confirmed_blank)
    visible = form001.visible_fields(data)
    blank_confirmed = [k for k in draft.confirmed_blank if k in visible and not data.get(k)]
    review = [k for k in draft.needs_review if k in visible]
    image_problem = None
    if data.get("residence_type") in PERMANENT_TYPES:
        if effective_residence_image(draft)[0] is None and not draft.residence_image_omitted:
            image_problem = "برای تابعیت و اقامت دائم، تصویر مدرک اقامت باید انتخاب شود یا خالی‌ماندن قاب تأیید شود."
        elif draft.residence_image_id and draft.residence_image.set_aside_at is not None:
            image_problem = "تصویر انتخاب‌شده کنار گذاشته شده است؛ تصویر دیگری انتخاب کنید."
    return {
        "errors": errors,
        "missing": missing,
        "blank_confirmed": blank_confirmed,
        "needs_review": review,
        "image_problem": image_problem,
        "ready": not (errors or missing or review or image_problem),
        # خالی‌ماندن تأییدشده معادل تکمیل نیست؛ فرم ذخیره می‌شود ولی «کامل» نیست.
        "complete": not (errors or missing or review or image_problem or blank_confirmed),
    }


def snapshot(draft):
    data = data_of(draft)
    visible = form001.visible_fields(data)
    values = {k: data[k] for k in visible}
    age_state = form001.is_minor(data)
    if age_state is not False or "birth_date" in draft.needs_review:
        values["bottom_declaration_name"] = (
            values.get("parent_declarant_name", "")
            if age_state is True and "birth_date" not in draft.needs_review else ""
        )
    if values.get("last_exit_border") == borders.OTHER:
        values["last_exit_border_printed"] = values.get("last_exit_border_other", "")
    elif "last_exit_border" in values:
        values["last_exit_border_printed"] = values["last_exit_border"]
    image, _ = effective_residence_image(draft)
    values["residence_image_attachment"] = image.pk if image is not None else None
    values["residence_image_omitted"] = draft.residence_image_omitted
    values["residence_image_crop"] = draft.residence_image_crop
    return values


def _residence_image_bytes(draft):
    """بایت‌های تصویر قاب؛ PDF مدرک اقامت صفحه اولش به تصویر تبدیل می‌شود."""
    attachment, _ = effective_residence_image(draft)
    if attachment is None or attachment.set_aside_at is not None:
        return None
    stored = attachment.stored_file
    if stored.is_pdf:
        return doc_preview.render_pdf_page_png(stored, 0, width=1400)
    with stored.working_file.open("rb") as fh:
        return fh.read()


def _printable_snapshot(draft):
    """
    مقدار پیش‌نمایش و چاپ: هر مقداری که هنوز «نیازمند تأیید» است (مثل مرز پیش‌فرض یا محل صدور پیش‌فرض) خالی می‌ماند و
    به‌عنوان مقدار انتخاب‌شده چاپ نمی‌شود تا مسئول دفتر جداگانه تأیید کند (جواب CTO دور ۱۵ مورد ۴۱ و گزارش آزمون دفتر).
    نسخه تأییدشده هیچ مقدار تأییدنشده‌ای ندارد؛ پس برای آن این حذف اثری ندارد.
    """
    values = snapshot(draft)
    for key in draft.needs_review or []:
        values.pop(key, None)
        if key == "last_exit_border":
            values.pop("last_exit_border_printed", None)
            values.pop("last_exit_border_other", None)
    return values


def _build_pdf(draft):
    return form001_pdf.build_pdf(_printable_snapshot(draft), _residence_image_bytes(draft), draft.residence_image_crop)


def print_pdf(membership, case):
    """PDF برای دکمه «چاپ فرم»: همان تابع ساخت PDF نسخه تأییدشده و همان خروجی پیش‌نمایش رسمی (بند ۱۰۳)."""
    draft = get_draft(membership, case)
    return _build_pdf(draft), draft.needs_review or []


def preview_png(membership, case, width=1100):
    """پیش‌نمایش پیش‌نویس جاری؛ از همان تابع ساخت PDF نسخه تأییدشده استفاده می‌کند (بند ۱۰۳)."""
    draft = get_draft(membership, case)
    return pdfkit.render_png(_build_pdf(draft), width=width)


def version_pdf(membership, case, number):
    _require_view(membership, case)
    try:
        return FormVersion.objects.get(case=case, form_code=form001.FORM_CODE, number=number)
    except FormVersion.DoesNotExist:
        raise PermissionDenied("نسخه یافت نشد.")


def approve_version(membership, case):
    """تأیید و ذخیره نسخه جدید. نسخه‌های قبلی با تاریخ و ذخیره‌کننده حفظ می‌شوند (بند ۴۵)."""
    _require_approver(membership, case)
    with transaction.atomic():
        draft = Form001Draft.objects.select_for_update().get(case=case)
        st = status(case, draft)
        if not st["ready"]:
            raise ValidationError("فرم هنوز آماده ذخیره نیست؛ موارد فهرست‌شده را برطرف کنید.")
        last = FormVersion.objects.filter(case=case, form_code=form001.FORM_CODE).aggregate(n=Max("number"))["n"] or 0
        # بدون قالب رسمی معتبر یا اگر متنی جا نشود، نسخه ذخیره نمی‌شود (خروجی غیررسمی ساخته نمی‌شود).
        pdf_bytes = _build_pdf(draft)
        values = snapshot(draft)
        version = FormVersion(
            case=case,
            form_code=form001.FORM_CODE,
            template_label=form001.DEFINITION.template_label,
            number=last + 1,
            data=values,
            confirmed_blank=st["blank_confirmed"],
            saved_by=membership.user,
            pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
            template_sha256=form001_pdf.TEMPLATE_SHA256,
        )
        version.pdf_file.save(form001_pdf.output_filename(values), ContentFile(pdf_bytes), save=False)
        version.save()
        log_action(membership, "form001.version_saved", case, number=version.number)
    return version


def versions(membership, case):
    _require_view(membership, case)
    rows = list(FormVersion.objects.filter(case=case, form_code=form001.FORM_CODE))
    # فقط عنوان نقش نشان داده می‌شود، نه نام شخصی (docs/cto-answers-14.md، D5)
    roles = {m.user_id: m.get_role_display() for m in
             Membership.objects.filter(office=case.office, user_id__in={v.saved_by_id for v in rows})}
    for v in rows:
        v.saved_role = roles.get(v.saved_by_id, "همکار")
    return rows
