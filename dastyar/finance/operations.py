"""عملیات مالی پرونده. همه با بررسی دسترسی سمت سرور و ثبت در سابقه (ActionLog)."""

import datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from dastyar.cases.operations import get_case
from dastyar.core.access import Permission, log_action, require
from dastyar.core.digits import to_latin

from . import calc
from .models import (CaseShare, CustomerPayment, Currency, EntryKind, FinanceEntry, KIND_CURRENCY, PaymentMethod,
                     RECEIVER_ROLES, SettlementMark)

MAX_AMOUNT = Decimal("1000000")


def parse_amount(raw, allow_zero=True):
    """مبلغ: ارقام فارسی/عربی/لاتین، جداکننده هزارگان و ممیز عربی پذیرفته؛ حداکثر دو رقم اعشار؛ منفی نه."""
    text = to_latin(raw).replace(",", "").replace("٬", "").replace("٫", ".").replace(" ", "").strip()
    if not text:
        raise ValidationError("مبلغ را وارد کنید. خالی با صفر فرق دارد.")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValidationError("مبلغ عدد معتبر نیست.")
    if not value.is_finite() or value < 0:
        raise ValidationError("مبلغ نمی‌تواند منفی باشد.")
    if value != value.quantize(calc.CENT):
        raise ValidationError("مبلغ حداکثر دو رقم اعشار دارد.")
    if value > MAX_AMOUNT:
        raise ValidationError("مبلغ بیش از حد مجاز است.")
    if value == 0 and not allow_zero:
        raise ValidationError("مبلغ باید بیشتر از صفر باشد.")
    return calc.money(value)


def _case(membership, case_id, edit=False):
    require(membership, Permission.VIEW_FINANCE)
    if edit:
        require(membership, Permission.EDIT_FINANCE)
    return get_case(membership, case_id)


def _guard_open(case):
    # پرونده بسته‌شده مالی‌اش دست‌نخورده می‌ماند؛ اصلاح بعد از بستن باید صریح و با تصمیم دفتر باشد
    if not case.is_open:
        raise ValidationError("پرونده بسته شده است؛ ثبت یا اصلاح مالی بعد از بستن مجاز نیست.")


def _unmark(case, membership):
    """اگر تسویه علامت خورده بود و رقم عوض شد، علامت برداشته می‌شود تا بی‌صدا نماند."""
    if SettlementMark.objects.filter(case=case).exists():
        SettlementMark.objects.filter(case=case).delete()
        log_action(membership, "finance.settlement_unmarked", case, reason="amounts_changed")


def snapshot(membership, case_id):
    """همه اطلاعات مالی پرونده برای نمایش: ردیف‌ها، پرداخت‌ها، مانده‌ها، درصد و تسویه."""
    case = _case(membership, case_id)
    entries = list(case.finance_entries.all())
    payments = list(case.customer_payments.all())
    share = CaseShare.objects.filter(case=case).first()
    percent = share.percent if share else None
    result = calc.settlement(entries, payments, percent)
    marks = {m.payment_id: m for m in SettlementMark.objects.filter(case=case)}
    for row in result["rows"]:
        mark = marks.get(row["payment_id"])
        row["mark"] = mark
        row["stale"] = bool(mark and (mark.direction, mark.amount) != (row["direction"], row["amount"]))
    tariffs = case.service.definition.tariffs
    kinds_present = {e.kind for e in entries if e.is_active}
    return {
        "case": case, "entries": entries, "payments": payments, "share": share, "percent": percent,
        "totals": calc.totals(entries), "paid": calc.paid_totals(payments), "balances": calc.balances(entries, payments),
        "settlement": result, "tariffs": tariffs,
        "reference_base": calc.reference_totals(tariffs, set()),
        "reference_full": calc.reference_totals(tariffs, {t["kind"] for t in tariffs if t["optional"]}),
        "addable_kinds": [k for k in EntryKind if k == EntryKind.OUTSIDE_SERVICE or k.value not in kinds_present],
    }


def add_entry(membership, case_id, kind, amount, note=""):
    case = _case(membership, case_id, edit=True)
    _guard_open(case)
    if kind not in EntryKind.values:
        raise ValidationError("نوع هزینه معتبر نیست.")
    value = parse_amount(amount)
    if kind == EntryKind.OUTSIDE_SERVICE and not note.strip():
        raise ValidationError("برای خدمات خارج توضیح لازم است.")
    try:
        with transaction.atomic():
            entry = FinanceEntry.objects.create(
                case=case, kind=kind, amount=value, currency=KIND_CURRENCY[EntryKind(kind)].value,
                note=note.strip()[:200], created_by=membership.user,
            )
            _unmark(case, membership)
    except IntegrityError:
        raise ValidationError("این قلم قبلاً ثبت شده است؛ برای تغییر مبلغ آن را اصلاح کنید.")
    log_action(membership, "finance.entry_added", case, kind=kind, currency=entry.currency, amount=str(value))
    return entry


def amend_entry(membership, case_id, entry_id, amount, reason):
    """اصلاح مبلغ با دلیل؛ مبلغ قبلی در تاریخچه می‌ماند (گزارش «تاریخچه اصلاح مبلغ»)."""
    case = _case(membership, case_id, edit=True)
    _guard_open(case)
    value = parse_amount(amount)
    if not (reason or "").strip():
        raise ValidationError("دلیل اصلاح را بنویسید.")
    with transaction.atomic():
        entry = FinanceEntry.objects.select_for_update().get(pk=entry_id, case=case, voided_at__isnull=True)
        if entry.amount == value:
            raise ValidationError("مبلغ جدید با مبلغ فعلی یکسان است.")
        entry.history = entry.history + [{
            "at": timezone.now().isoformat(), "by_role": membership.role,
            "old": str(entry.amount), "new": str(value), "reason": reason.strip()[:200],
        }]
        old, entry.amount = entry.amount, value
        entry.save(update_fields=["amount", "history"])
        _unmark(case, membership)
    log_action(membership, "finance.entry_amended", case, kind=entry.kind, old=str(old), new=str(value))
    return entry


def void_entry(membership, case_id, entry_id, reason):
    case = _case(membership, case_id, edit=True)
    _guard_open(case)
    if not (reason or "").strip():
        raise ValidationError("دلیل باطل‌کردن را بنویسید.")
    with transaction.atomic():
        entry = FinanceEntry.objects.select_for_update().get(pk=entry_id, case=case, voided_at__isnull=True)
        entry.voided_at = timezone.now()
        entry.history = entry.history + [{"at": entry.voided_at.isoformat(), "by_role": membership.role,
                                          "old": str(entry.amount), "new": None, "reason": reason.strip()[:200]}]
        entry.save(update_fields=["voided_at", "history"])
        _unmark(case, membership)
    log_action(membership, "finance.entry_voided", case, kind=entry.kind, amount=str(entry.amount))
    return entry


def add_payment(membership, case_id, amount, currency, method, received_by, paid_on=None, note=""):
    case = _case(membership, case_id, edit=True)
    _guard_open(case)
    value = parse_amount(amount, allow_zero=False)
    if currency not in Currency.values:
        raise ValidationError("ارز معتبر نیست.")
    if method not in PaymentMethod.values:
        raise ValidationError("روش پرداخت معتبر نیست.")
    if received_by not in [r.value for r in RECEIVER_ROLES]:
        raise ValidationError("دریافت‌کننده پول را مشخص کنید.")
    if isinstance(paid_on, str):
        try:
            paid_on = datetime.date.fromisoformat(to_latin(paid_on).strip())
        except ValueError:
            raise ValidationError("تاریخ پرداخت معتبر نیست (سال-ماه-روز).")
    paid_on = paid_on or timezone.localdate()
    if paid_on > timezone.localdate():
        raise ValidationError("تاریخ پرداخت در آینده است.")
    with transaction.atomic():
        payment = CustomerPayment.objects.create(
            case=case, amount=value, currency=currency, method=method, received_by=received_by, paid_on=paid_on,
            note=note.strip()[:200], created_by=membership.user,
        )
        # پرداخت تازه علامت قسط‌های قبلی را برنمی‌دارد؛ هر قسط جدا حساب می‌شود
    log_action(membership, "finance.payment_added", case, currency=currency, amount=str(value), method=method,
               received_by=received_by)
    return payment


def void_payment(membership, case_id, payment_id, reason):
    case = _case(membership, case_id, edit=True)
    _guard_open(case)
    if not (reason or "").strip():
        raise ValidationError("دلیل باطل‌کردن را بنویسید.")
    with transaction.atomic():
        payment = CustomerPayment.objects.select_for_update().get(pk=payment_id, case=case, voided_at__isnull=True)
        payment.voided_at = timezone.now()
        payment.note = (payment.note + f" [باطل: {reason.strip()[:100]}]").strip()[:200]
        payment.save(update_fields=["voided_at", "note"])
        _unmark(case, membership)
    log_action(membership, "finance.payment_voided", case, currency=payment.currency, amount=str(payment.amount))
    return payment


def set_share_percent(membership, case_id, percent):
    """فقط مدیر (مجوز SET_SHARE_PERCENT). پیش‌فرض ندارد؛ هر تغییر با مقدار قبلی در تاریخچه می‌ماند."""
    require(membership, Permission.SET_SHARE_PERCENT)
    case = _case(membership, case_id)
    _guard_open(case)
    value = parse_amount(percent)
    if value > 100:
        raise ValidationError("درصد بین ۰ تا ۱۰۰ باشد.")
    with transaction.atomic():
        share, _ = CaseShare.objects.select_for_update().get_or_create(case=case)
        if share.percent == value:
            raise ValidationError("این درصد قبلاً ثبت شده است.")
        share.history = share.history + [{"at": timezone.now().isoformat(),
                                          "old": None if share.percent is None else str(share.percent), "new": str(value)}]
        share.percent, share.set_by, share.set_at = value, membership.user, timezone.now()
        share.save()
        _unmark(case, membership)
    log_action(membership, "finance.share_set", case, percent=str(value))
    return share


def last_office_percent(membership):
    """آخرین درصدی که مدیر در این دفتر ثبت کرده؛ فقط پیشنهاد دکمه، هرگز پیش‌فرض خودکار نیست."""
    require(membership, Permission.SET_SHARE_PERCENT)
    row = (CaseShare.objects.filter(case__office=membership.office, percent__isnull=False)
           .order_by("-set_at").first())
    return row.percent if row else None


def mark_settled(membership, case_id, payment_id, settled):
    """ستون «تسویه شد؟» (بند ۸۵) به‌ازای هر پرداخت رسیده: فقط وقتی سهم همان پرداخت محاسبه شده است."""
    case = _case(membership, case_id, edit=True)
    with transaction.atomic():
        payment = CustomerPayment.objects.select_for_update().get(pk=payment_id, case=case, voided_at__isnull=True)
        existing = SettlementMark.objects.filter(payment=payment).first()
        if not settled:
            if existing:
                existing.delete()
                log_action(membership, "finance.settlement_unmarked", case, reason="manual", payment=payment.pk)
            return None
        res = snapshot(membership, case_id)["settlement"]
        row = next((r for r in res["rows"] if r["payment_id"] == payment.pk), None)
        if res["status"] != "ready" or row is None:
            raise ValidationError("تسویه هنوز قطعی نیست: " + res.get("reason", "این پرداخت در محاسبه نیست."))
        if existing:
            existing.delete()
        mark = SettlementMark.objects.create(
            case=case, payment=payment, direction=row["direction"], amount=row["amount"], settled_at=timezone.now(),
            settled_by=membership.user,
        )
    log_action(membership, "finance.settled", case, payment=payment.pk, direction=mark.direction, amount=str(mark.amount))
    return mark


def daily_rows(membership, day=None):
    """ردیف‌های تسویه روزانه: به‌ازای هر پرداختِ رسیده در این روز (بند ۸۵)."""
    require(membership, Permission.VIEW_FINANCE)
    from dastyar.cases.operations import visible_cases

    day = day or timezone.localdate()
    case_ids = (CustomerPayment.objects.filter(case__in=visible_cases(membership), paid_on=day, voided_at__isnull=True)
                .values_list("case_id", flat=True).distinct())
    rows = []
    for cid in case_ids:
        snap = snapshot(membership, cid)
        res = snap["settlement"]
        today_payments = {p.pk: p for p in snap["payments"] if p.paid_on == day and p.is_active}
        for pid, payment in today_payments.items():
            row = next((r for r in res["rows"] if r["payment_id"] == pid), None)
            rows.append({"case": snap["case"], "payment": payment, "row": row, "reason": res.get("reason", ""),
                         "usd": payment.currency == "USD"})
    rows.sort(key=lambda r: (r["case"].number, r["payment"].pk))
    return rows
