import re

from django import template
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

from dastyar.core import digits, jalali

register = template.Library()


@register.filter
def fa(value):
    """نمایش عدد با ارقام فارسی (تابع مشترک: core/digits.py)."""
    return digits.to_persian(value)


@register.filter
def shamsi(value):
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value).date()
    return jalali.jalali_numeric(value)


@register.filter
def both_dates(value):
    """تاریخ شمسی و میلادی کنار هم (چک‌لیست بند ۶)."""
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value).date()
    return mark_safe(f'{jalali.jalali_numeric(value)} — <bdi dir="ltr">{digits.to_persian(value.isoformat())}</bdi>')


_LATIN_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-_]*")


@register.filter
def bidi(value):
    """بخش‌های لاتین و عددی متن فارسی را جدا می‌کند تا ترتیبشان در راست‌به‌چپ به هم نریزد."""
    text = escape("" if value is None else str(value))
    return mark_safe(_LATIN_RUN.sub(lambda m: f'<bdi dir="ltr">{m.group(0)}</bdi>', text))


@register.filter
def get_item(mapping, key):
    return mapping.get(key, key) if hasattr(mapping, "get") else key


@register.filter
def clock(value):
    """ساعت و دقیقه با ارقام فارسی."""
    if not value:
        return ""
    if hasattr(value, "hour"):
        value = timezone.localtime(value)
    return digits.to_persian(value.strftime("%H:%M"))


@register.filter
def numeric_field(value, key):
    """مقدار فیلد فرم ۰۰۱ برای نمایش: عددی‌ها فارسی، بقیه همان‌طور که هستند."""
    from dastyar.passport_renewal import form001

    return form001.display_value(key, value)


@register.filter
def money(value):
    """مبلغ با جداکننده هزارگان و ارقام فارسی؛ اعشار فقط وقتی هست (چک‌لیست ۸۷). مقدار اصلی تغییر نمی‌کند."""
    if value is None or value == "":
        return ""
    from decimal import Decimal

    d = Decimal(value)
    text = f"{d:,.2f}" if d != d.to_integral_value() else f"{d:,.0f}"
    return digits.to_persian(text.replace(",", "٬").replace(".", "٫"))


@register.filter
def percent(value):
    """درصد با علامت ٪ و ارقام فارسی."""
    if value is None or value == "":
        return ""
    from decimal import Decimal

    d = Decimal(value)
    text = f"{d:.2f}" if d != d.to_integral_value() else f"{d:.0f}"
    return digits.to_persian(text.replace(".", "٫")) + "٪"
