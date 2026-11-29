"""
قانون اعداد (جواب CTO دور پنجم) — تنها نقطه تبدیل ارقام در کل سامانه.

- ذخیره‌سازی: همه عددها لاتین (0-9). اعتبارسنجی و هرچه به میخک می‌رود روی لاتین است.
- نمایش: هرجا صاحب کار عدد می‌بیند، فارسی (۰-۹)؛ در اپ و روی فرم ۰۰۱ چاپی.
- ورودی: ارقام فارسی و عربی پذیرفته و هنگام ذخیره یا جست‌وجو به لاتین تبدیل می‌شوند.
- استثنا: شماره گذرنامه (لاتین می‌ماند) و متن‌های لاتین مثل نشانی انگلیسی، ایمیل و نام فایل.
- استثنای دور ششم: شماره‌های تماسی لاتین می‌مانند: نشانی/واحد، کد پستی، تلفن‌ها، «J-1». (کد ملی، تاریخ‌ها، شماره شناسنامه، شمارنده‌ها و شماره پرونده فارسی نمایش داده می‌شوند.)
"""

LATIN = "0123456789"
PERSIAN = "۰۱۲۳۴۵۶۷۸۹"
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"

_TO_LATIN = str.maketrans(PERSIAN + ARABIC_INDIC, LATIN + LATIN)
_TO_PERSIAN = str.maketrans(LATIN + ARABIC_INDIC, PERSIAN + PERSIAN)


def to_latin(value):
    """ارقام فارسی و عربی را به لاتین برمی‌گرداند (برای ذخیره، اعتبارسنجی و جست‌وجو)."""
    return ("" if value is None else str(value)).translate(_TO_LATIN)


def to_persian(value):
    """ارقام لاتین و عربی را به فارسی برمی‌گرداند (فقط برای نمایش)."""
    return ("" if value is None else str(value)).translate(_TO_PERSIAN)


def is_digit_char(ch):
    return ch in LATIN or ch in PERSIAN or ch in ARABIC_INDIC
