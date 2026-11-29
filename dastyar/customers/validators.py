"""اعتبارسنجی کد ملی با رقم کنترل (۱۰ رقمی بودن کافی نیست)."""

from django.core.exceptions import ValidationError

from dastyar.core.digits import to_latin


def normalize_digits(value):
    """ارقام فارسی و عربی ← لاتین (تابع مشترک: core/digits.py)."""
    return to_latin(value).strip()


def is_valid_national_id(value):
    code = normalize_digits(value)
    if len(code) != 10 or not code.isdigit():
        return False
    if len(set(code)) == 1:
        return False
    check = int(code[9])
    remainder = sum(int(code[i]) * (10 - i) for i in range(9)) % 11
    return check == remainder if remainder < 2 else check == 11 - remainder


def validate_national_id(value):
    if not is_valid_national_id(value):
        raise ValidationError("کد ملی معتبر نیست (رقم کنترل نادرست است یا ۱۰ رقم نیست).")
