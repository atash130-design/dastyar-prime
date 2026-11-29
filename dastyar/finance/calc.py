"""
محاسبه مالی بدون وابستگی به پایگاه داده (فقط Decimal). هیچ نرخ تبدیل ارز، درصد یا قاعده بازپرداخت فرض نمی‌شود.

- جمع فقط از مبالغ هم‌واحد (CAD و USD هرگز با هم جمع نمی‌شوند).
- تسویه: S = F × P / 100 سهم مسئول دفتر؛ M = F − S سهم مدیر (معماری ۹.۲).
  مسئول دفتر پول را گرفته ← M بدهی مسئول دفتر به مدیر.
  مدیر پول را گرفته ← S + پست + عکس + کارمزد مانی‌اوردر + خدمات خارج بدهی مدیر به مسئول دفتر.
- پرداخت چندمرحله‌ای، دریافت توسط دو نفر و بازپرداخت هنوز تصمیم دفتر است؛ در این حالت‌ها عدد تسویه ساخته نمی‌شود.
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


def settlement(entries, payments, percent):
    """
    نتیجه تسویه دوطرفه یا دلیل نشدن آن. خروجی: dict با status:
    "ready" (direction, debtor, creditor, amount, share_responsible, share_manager) یا "blocked" (reason).
    """
    active = [e for e in entries if e.voided_at is None]
    by_kind = {}
    for e in active:
        by_kind.setdefault(e.kind, []).append(e)
    office_fee = by_kind.get("office_fee")
    if not office_fee:
        return {"status": "blocked", "reason": "هزینه واقعی دفتر هنوز وارد نشده است."}
    if percent is None:
        return {"status": "blocked", "reason": "درصد سهم را مدیر هنوز ثبت نکرده است؛ تا آن موقع سهم قطعی نشان داده نمی‌شود."}
    cad = [p for p in payments if p.voided_at is None and p.currency == "CAD"]
    if not cad:
        return {"status": "blocked", "reason": "پرداختی از مشتری ثبت نشده است؛ گیرنده پول مشخص نیست."}
    if len(cad) > 1:
        return {"status": "blocked", "reason": "پرداخت چندمرحله‌ای یا دریافت توسط دو نفر: نحوه تسویه آن هنوز تصمیم دفتر است."}
    due = totals(active).get("CAD", Decimal("0"))
    if money(cad[0].amount) != due:
        return {"status": "blocked", "reason": "پرداخت با مجموع دلار کانادا برابر نیست (ناقص یا بیش‌پرداخت)؛ تسویه تا روشن‌شدن مبلغ قطعی نمی‌شود."}
    fee = Decimal(office_fee[0].amount)
    share_resp = money(fee * Decimal(percent) / Decimal(100))
    share_mgr = money(fee - share_resp)
    if cad[0].received_by == OFFICE_RESPONSIBLE:
        debtor, creditor, amount = OFFICE_RESPONSIBLE, MANAGER, share_mgr
    elif cad[0].received_by == MANAGER:
        extras = sum((Decimal(e.amount) for k in RESPONSIBLE_OWNED for e in by_kind.get(k, [])), Decimal("0"))
        debtor, creditor, amount = MANAGER, OFFICE_RESPONSIBLE, money(share_resp + extras)
    else:
        return {"status": "blocked", "reason": "گیرنده پول معتبر نیست."}
    return {
        "status": "ready", "direction": f"{debtor}>{creditor}", "debtor": debtor, "creditor": creditor,
        "amount": amount, "currency": "CAD", "share_responsible": share_resp, "share_manager": share_mgr,
    }


def reference_totals(tariffs, chosen_optional):
    """جمع تعرفه مصوب (مرجع، نه ثبت): پایه + اختیاری‌های انتخاب‌شده. فقط دلار کانادا."""
    total = Decimal("0")
    for t in tariffs:
        if t["currency"] == "CAD" and (not t["optional"] or t["kind"] in chosen_optional):
            total += Decimal(t["amount"])
    return money(total)
