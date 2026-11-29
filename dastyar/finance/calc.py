"""
محاسبه مالی بدون وابستگی به پایگاه داده (فقط Decimal). هیچ نرخ تبدیل ارز، درصد یا قاعده بازپرداخت فرض نمی‌شود.

- جمع فقط از مبالغ هم‌واحد (CAD و USD هرگز با هم جمع نمی‌شوند).
- تسویه به‌ازای هر پرداخت رسیده (قسط): S = F × P / 100 سهم مسئول دفتر؛ M = F − S سهم مدیر (معماری ۹.۲).
  مسئول دفتر پول را گرفته ← M بدهی مسئول دفتر به مدیر.
  مدیر پول را گرفته ← S + پست + عکس + کارمزد مانی‌اوردر + خدمات خارج بدهی مدیر به مسئول دفتر.
- هر قسط با گیرنده خودش حساب می‌شود (دریافت توسط دو نفر هم همین‌طور). بازپرداخت هنوز تصمیم دفتر است و ساخته نشده.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
OFFICE_RESPONSIBLE, MANAGER = "office_responsible", "manager"
# اقلامی که مالِ مسئول دفتر است و اگر مدیر پول را بگیرد، به او بدهکار است (بند ۸۳)
RESPONSIBLE_OWNED = ("postage", "photo", "money_order_fee", "outside_service")


def money(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def totals(entries):
    """جمع هر ارز، جدا: {ارز: جمع}. ردیف‌های باطل‌شده نمی‌آیند."""
    out = {}
    for e in entries:
        if e.voided_at is None:
            out[e.currency] = out.get(e.currency, Decimal("0")) + Decimal(e.amount)
    return {c: money(v) for c, v in out.items()}


def paid_totals(payments):
    out = {}
    for p in payments:
        if p.voided_at is None:
            out[p.currency] = out.get(p.currency, Decimal("0")) + Decimal(p.amount)
    return {c: money(v) for c, v in out.items()}


def balances(entries, payments):
    """مانده‌حساب مشتری به‌تفکیک ارز: مثبت = بدهکار، صفر = تسویه، منفی = بیش‌پرداخت."""
    due, paid = totals(entries), paid_totals(payments)
    return {c: money(due.get(c, Decimal("0")) - paid.get(c, Decimal("0"))) for c in sorted(set(due) | set(paid))}


def _cum(total, paid, due):
    """سهم تجمعی یک جزء از مبلغ کل تا مبلغ پرداخت‌شده (تناسبی)؛ مجموع سهم‌ها در پرداخت کامل دقیقاً برابر کل می‌شود."""
    if due <= 0:
        return Decimal("0.00")
    return money(Decimal(total) * min(paid, due) / due)


def settlement(entries, payments, percent):
    """
    تسویه به‌ازای هر پرداخت رسیده (docs: جواب CTO سؤال ۱ قدم ۷): هر قسط که برسد، سهم‌ها روی همان مبلغ رسیده
    حساب می‌شود و باقی‌مانده باز می‌ماند تا پرداخت کامل شود. تقسیم قسط‌ها تناسبی است (هزینه دفتر و اقلام
    مسئول دفتر هر کدام به نسبت مبلغ رسیده به مجموع دلار کانادا).
    خروجی: status = "blocked" (reason) یا "ready" با rows (به‌ازای هر پرداخت دلار کانادا)، remaining و overpaid.
    """
    active = [e for e in entries if e.voided_at is None]
    by_kind = {}
    for e in active:
        by_kind.setdefault(e.kind, []).append(e)
    office_fee = by_kind.get("office_fee")
    if not office_fee:
        return {"status": "blocked", "reason": "هزینه واقعی دفتر هنوز وارد نشده است.", "rows": []}
    if percent is None:
        return {"status": "blocked", "reason": "درصد سهم را مدیر هنوز ثبت نکرده است؛ تا آن موقع سهم قطعی نشان داده نمی‌شود.", "rows": []}
    cad = [p for p in payments if p.voided_at is None and p.currency == "CAD"]
    if not cad:
        return {"status": "blocked", "reason": "پرداختی از مشتری ثبت نشده است؛ گیرنده پول مشخص نیست.", "rows": []}
    due = totals(active).get("CAD", Decimal("0"))
    fee = Decimal(office_fee[0].amount)
    extras = sum((Decimal(e.amount) for k in RESPONSIBLE_OWNED for e in by_kind.get(k, [])), Decimal("0"))
    share_resp_total = money(fee * Decimal(percent) / Decimal(100))
    share_mgr_total = money(fee - share_resp_total)
    rows, paid_before = [], Decimal("0")
    for p in sorted(cad, key=lambda p: (getattr(p, "paid_on", None) or 0, getattr(p, "pk", 0) or 0)):
        paid_after = paid_before + Decimal(p.amount)
        part = lambda total: money(_cum(total, paid_after, due) - _cum(total, paid_before, due))
        s_resp, s_mgr, extra = part(share_resp_total), part(share_mgr_total), part(extras)
        if p.received_by == OFFICE_RESPONSIBLE:
            debtor, creditor, amount = OFFICE_RESPONSIBLE, MANAGER, s_mgr
        elif p.received_by == MANAGER:
            debtor, creditor, amount = MANAGER, OFFICE_RESPONSIBLE, money(s_resp + extra)
        else:
            return {"status": "blocked", "reason": "گیرنده پول معتبر نیست.", "rows": []}
        rows.append({
            "payment_id": getattr(p, "pk", None), "paid": money(p.amount), "received_by": p.received_by,
            "direction": f"{debtor}>{creditor}", "debtor": debtor, "creditor": creditor, "amount": amount,
            "currency": "CAD", "share_responsible": s_resp, "share_manager": s_mgr,
        })
        paid_before = paid_after
    return {
        "status": "ready", "rows": rows, "due": due, "paid": money(paid_before),
        "remaining": money(max(due - paid_before, Decimal("0"))), "overpaid": money(max(paid_before - due, Decimal("0"))),
    }


def reference_totals(tariffs, chosen_optional):
    """جمع تعرفه مصوب (مرجع، نه ثبت): پایه + اختیاری‌های انتخاب‌شده. فقط دلار کانادا."""
    total = Decimal("0")
    for t in tariffs:
        if t["currency"] == "CAD" and (not t["optional"] or t["kind"] in chosen_optional):
            total += Decimal(t["amount"])
    return money(total)
