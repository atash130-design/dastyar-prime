import re

from django import template
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

from dastyar.core import jalali

register = template.Library()


@register.filter
def fa(value):
    """نمایش عدد با ارقام فارسی."""
    return jalali.to_persian_digits("" if value is None else value)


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
    return mark_safe(f'{jalali.jalali_numeric(value)} — <bdi dir="ltr">{value.isoformat()}</bdi>')


_LATIN_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-_]*")


@register.filter
def bidi(value):
    """بخش‌های لاتین و عددی متن فارسی را جدا می‌کند تا ترتیبشان در راست‌به‌چپ به هم نریزد."""
    text = escape("" if value is None else str(value))
    return mark_safe(_LATIN_RUN.sub(lambda m: f'<bdi dir="ltr">{m.group(0)}</bdi>', text))


@register.filter
def get_item(mapping, key):
    return mapping.get(key, key) if hasattr(mapping, "get") else key
