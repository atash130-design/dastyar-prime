"""
عملیات ثبت میخک، ارسال، رفع نقص و پیگیری. همه با بررسی دسترسی سمت سرور و ثبت در سابقه.

قواعد (چک‌لیست):
- ذخیره رسید: ثبت میخک مشخص می‌شود و کد رهگیری به نام تکمیلی می‌آید؛ شماره اصلی ثابت می‌ماند؛ وضعیت عوض نمی‌شود (۷۹).
- «ارسال‌شده» فقط بعد از ثبت ارسال واقعی بسته؛ «بسته‌شده» فقط بعد از ثبت ارسال گذرنامه جدید به مشتری و تأیید مسئول دفتر (۵۵، ۷۹).
- نامه رفع نقص پیگیری همان روز می‌سازد (۵۶).
- موعد پیگیری صدور: عادی ۴ هفته، فوری ۷ روز (انتهای بازه «۴ روز کاری تا یک هفته»؛ تفسیر باز).
"""

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from dastyar.cases.operations import can_edit_case, get_case, visible_cases
from dastyar.core.access import Permission, log_action, require
from dastyar.core.digits import to_latin
from dastyar.core.models import Membership
from dastyar.documents import operations as docs

from .models import (DeficiencyLetter, FollowUp, LetterKind, MikhakRegistration, Shipment, ShipmentKind, Speed)

NORMAL_DAYS, URGENT_DAYS = 28, 7


def _editable(membership, case_id):
    case = get_case(membership, case_id)
    if not can_edit_case(membership, case):
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    return case


def _date(raw, name="تاریخ", allow_future=False):
    if isinstance(raw, datetime.date):
        value = raw
    else:
        try:
            value = datetime.date.fromisoformat(to_latin(raw or "").strip())
        except ValueError:
            raise ValidationError(f"{name} معتبر نیست (سال-ماه-روز).")
    if not allow_future and value > timezone.localdate():
        raise ValidationError(f"{name} در آینده است.")
    return value


def _open_case(case):
    if not case.is_open:
        raise ValidationError("پرونده بسته شده است.")


def _complete_followups(case, membership, source):
    now = timezone.now()
    FollowUp.objects.filter(case=case, source=source, done_at__isnull=True).update(done_at=now, done_by=membership.user)


def _add_followup(case, membership, title, due, source="", assignee=None):
    return FollowUp.objects.create(case=case, title=title[:200], due_date=due, source=source, assignee=assignee,
                                   created_by=membership.user)


# ---------- رسید و کد رهگیری میخک ----------


def save_receipt(membership, case_id, uploaded, tracking_code, registered_on=None):
    case = _editable(membership, case_id)
    _open_case(case)
    code = (tracking_code or "").strip()
    if not code:
        raise ValidationError("کد رهگیری را وارد کنید.")
    if len(code) > 64:
        raise ValidationError("کد رهگیری بیش از حد طولانی است.")
    registered_on = _date(registered_on or timezone.localdate(), "تاریخ ثبت")
    existing = MikhakRegistration.objects.filter(case=case).first()
    if uploaded is None and existing is None:
        raise ValidationError("فایل رسید را انتخاب کنید.")
    with transaction.atomic():
        stored = docs.store_file(membership, case, uploaded) if uploaded is not None else existing.receipt
        if existing is None:
            MikhakRegistration.objects.create(case=case, receipt=stored, tracking_code=code, registered_on=registered_on,
                                              saved_by=membership.user)
            _complete_followups(case, membership, "ready_to_register")
            _add_followup(case, membership, "ارسال بسته به واشنگتن با UPS", timezone.localdate(), "receipt")
        else:
            old = existing.tracking_code
            existing.receipt, existing.tracking_code, existing.registered_on, existing.saved_by = stored, code, registered_on, membership.user
            existing.save()
        case.tracking_code = code  # نام تکمیلی؛ شماره اصلی تغییر نمی‌کند
        case.save(update_fields=["tracking_code"])
    log_action(membership, "fulfilment.receipt_saved" if existing is None else "fulfilment.receipt_updated", case,
               tracking_code=code)
    return case.mikhak_registration


# ---------- ارسال ----------


def record_shipment(membership, case_id, kind, tracking_number, shipped_on=None, speed="", note=""):
    case = _editable(membership, case_id)
    _open_case(case)
    if kind not in ShipmentKind.values:
        raise ValidationError("نوع ارسال معتبر نیست.")
    shipped_on = _date(shipped_on or timezone.localdate(), "تاریخ ارسال")
    # شماره رهگیری UPS همیشه لاتین است (ذخیره و نمایش): ارقام فارسی و عربی به لاتین، بدون فاصله، حروف بزرگ (جواب CTO دور ۱۶)
    number = "".join(to_latin(tracking_number or "").split()).upper()[:64]
    if kind == ShipmentKind.INITIAL:
        if not MikhakRegistration.objects.filter(case=case).exists():
            raise ValidationError("اول رسید و کد رهگیری میخک را ذخیره کنید؛ بعد بسته ارسال می‌شود.")
        if speed not in Speed.values:
            raise ValidationError("عادی یا فوری بودن را مشخص کنید.")
    else:
        speed = ""
        if not Shipment.objects.filter(case=case, kind=ShipmentKind.INITIAL, voided_at__isnull=True).exists():
            raise ValidationError("ارسال گذرنامه جدید فقط بعد از ارسال بسته اولیه ثبت می‌شود.")
        if not number:
            raise ValidationError("شماره رهگیری ارسال گذرنامه جدید را وارد کنید.")
    try:
        with transaction.atomic():
            shipment = Shipment.objects.create(case=case, kind=kind, tracking_number=number, shipped_on=shipped_on,
                                               speed=speed, note=note.strip()[:200], created_by=membership.user)
            if kind == ShipmentKind.INITIAL:
                _complete_followups(case, membership, "receipt")
                days = URGENT_DAYS if speed == Speed.URGENT else NORMAL_DAYS
                _add_followup(case, membership, "پیگیری صدور گذرنامه", shipped_on + datetime.timedelta(days=days), "shipment_initial")
            else:
                _complete_followups(case, membership, "shipment_initial")
                _add_followup(case, membership, "تأیید مسئول دفتر و بستن پرونده", timezone.localdate(), "shipment_new")
    except IntegrityError:
        raise ValidationError("این ارسال قبلاً ثبت شده است.")
    log_action(membership, "fulfilment.shipment_recorded", case, kind=kind, speed=speed)
    return shipment


def void_shipment(membership, case_id, shipment_id, reason):
    case = _editable(membership, case_id)
    _open_case(case)
    if not (reason or "").strip():
        raise ValidationError("دلیل باطل‌کردن را بنویسید.")
    shipment = Shipment.objects.get(pk=shipment_id, case=case, voided_at__isnull=True)
    if shipment.kind == ShipmentKind.INITIAL and case.status in ("sent", "closed"):
        raise ValidationError("پرونده در مرحله «ارسال‌شده» یا بعد از آن است؛ ارسال اولیه را نمی‌توان باطل کرد.")
    shipment.voided_at = timezone.now()
    shipment.note = (shipment.note + f" [باطل: {reason.strip()[:100]}]").strip()[:200]
    shipment.save(update_fields=["voided_at", "note"])
    log_action(membership, "fulfilment.shipment_voided", case, kind=shipment.kind)
    return shipment


def has_shipment(case, kind):
    return Shipment.objects.filter(case=case, kind=kind, voided_at__isnull=True).exists()


# ---------- رفع نقص ----------


def add_letter(membership, case_id, kind, received_on, note, uploaded=None):
    case = _editable(membership, case_id)
    _open_case(case)
    if kind not in LetterKind.values:
        raise ValidationError("نوع نامه رفع نقص را انتخاب کنید.")
    note = (note or "").strip()
    if not note:
        raise ValidationError("خلاصه نقص را بنویسید.")
    received_on = _date(received_on or timezone.localdate(), "تاریخ دریافت")
    with transaction.atomic():
        stored = docs.store_file(membership, case, uploaded) if uploaded is not None else None
        letter = DeficiencyLetter.objects.create(case=case, kind=kind, received_on=received_on, note=note[:300],
                                                 file=stored, created_by=membership.user)
        _add_followup(case, membership, f"رفع نقص: {note[:150]}", timezone.localdate(), "letter")
    log_action(membership, "fulfilment.letter_saved", case, kind=kind)
    return letter


# ---------- پیگیری‌ها ----------


def add_followup(membership, case_id, title, due, assignee_id=None):
    case = _editable(membership, case_id)
    title = (title or "").strip()
    if not title:
        raise ValidationError("عنوان پیگیری را بنویسید.")
    due = _date(due, "موعد", allow_future=True)
    assignee = None
    if assignee_id:
        assignee = Membership.objects.filter(pk=assignee_id, office=membership.office, is_active=True).first()
        if assignee is None:
            raise ValidationError("مسئول پیگیری معتبر نیست.")
    fu = _add_followup(case, membership, title, due, "", assignee)
    log_action(membership, "fulfilment.followup_added", case, title=title[:80])
    return fu


def set_followup_done(membership, case_id, followup_id, done):
    case = _editable(membership, case_id)
    fu = FollowUp.objects.get(pk=followup_id, case=case)
    fu.done_at, fu.done_by = (timezone.now(), membership.user) if done else (None, None)
    fu.save(update_fields=["done_at", "done_by"])
    log_action(membership, "fulfilment.followup_done" if done else "fulfilment.followup_reopened", case, title=fu.title[:80])
    return fu


def followups_for(membership, include_done=False):
    """پیگیری‌های قابل‌دیدن برای کاربر (فقط پرونده‌های قابل‌دیدن او)."""
    qs = FollowUp.objects.filter(case__in=visible_cases(membership)).select_related("case", "assignee")
    return qs if include_done else qs.filter(done_at__isnull=True)


def overdue_count(membership):
    return followups_for(membership).filter(due_date__lt=timezone.localdate()).count()


# ---------- شرط‌ها و هشدارها ----------


def passport_status_guard(to_status):
    def guard(case):
        if to_status == "sent" and not has_shipment(case, ShipmentKind.INITIAL):
            return ["تا ارسال واقعی بسته اولیه به واشنگتن ثبت نشود، وضعیت «ارسال‌شده» ثبت نمی‌شود."]
        if to_status == "closed" and not has_shipment(case, ShipmentKind.NEW_PASSPORT):
            return ["پرونده فقط با ثبت ارسال گذرنامه جدید به مشتری و تأیید مسئول دفتر بسته می‌شود."]
        return []
    return guard


def warnings(case):
    """هشدارهای متناسب با مرحله (بند ۶۶). فقط هشدارند؛ شرط تازه‌ای برای پایان پرونده نیستند."""
    from dastyar.documents.operations import completion

    out = []
    status = case.status
    comp = completion(case)
    if comp["missing"] and status != "closed":
        out.append("مدرک اجباری دریافت‌نشده: " + "، ".join(comp["missing"]))
    registered = MikhakRegistration.objects.filter(case=case).exists()
    late = status in ("ready_mikhak", "sent", "closed")
    from dastyar.finance.models import CustomerPayment
    from dastyar.finance import calc

    if late and not CustomerPayment.objects.filter(case=case, voided_at__isnull=True).exists():
        out.append("پرداختی از مشتری ثبت نشده است (پرداخت پیش از ثبت میخک).")
    if status in ("sent", "closed") and not registered:
        out.append("رسید و کد رهگیری میخک ثبت نشده است.")
    if late:
        bal = calc.balances(case.finance_entries.all(), case.customer_payments.all()).get("CAD", 0)
        if bal > 0:
            out.append(f"مانده‌حساب مشتری (دلار کانادا) باز است: {bal}")
    return out
