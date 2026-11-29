"""
تشخیص مشتری احتمالاً تکراری (تصمیم CTO):
کلید اصلی کد ملی؛ در نبود آن تلفن + نام خانوادگی.
فقط هشدار می‌دهد؛ ادغام خودکار ممنوع است و مسئول دفتر تصمیم می‌گیرد.
فقط مشتریان همان دفتر بررسی می‌شوند و هیچ اطلاعات پرونده‌ای برگردانده نمی‌شود.
"""

import re

from django.core.exceptions import PermissionDenied
from django.db.models import Q

from dastyar.core.access import FULL, Permission, require

from .models import Customer
from .validators import normalize_digits


def _phone_digits(value):
    return re.sub(r"\D", "", normalize_digits(value))


def find_possible_duplicates(membership, national_id="", phone="", last_name=""):
    """خروجی: (نوع تطبیق، فهرست مشتریان). نوع: "national_id" یا "phone_last_name" یا None."""
    if require(membership, Permission.EDIT_CASES) != FULL:
        raise PermissionDenied("این عملیات برای نقش شما مجاز نیست.")
    office_customers = Customer.objects.filter(office=membership.office)

    code = normalize_digits(national_id)
    if code:
        matches = list(office_customers.filter(national_id=code))
        if matches:
            return "national_id", matches

    digits = _phone_digits(phone)
    surname = (last_name or "").strip()
    if digits and surname:
        candidates = office_customers.filter(
            Q(last_name_en__iexact=surname) | Q(last_name_fa=surname)
        )
        matches = [
            c for c in candidates
            if digits in (_phone_digits(c.phone_mobile), _phone_digits(c.phone_home))
        ]
        if matches:
            return "phone_last_name", matches
    return None, []
