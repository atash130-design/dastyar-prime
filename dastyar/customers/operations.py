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


EDITABLE_FIELDS = (
    "first_name_fa", "last_name_fa", "first_name_en", "last_name_en",
    "national_id", "phone_mobile", "phone_home", "email",
)


def update_customer(membership, case, data):
    """اصلاح مشخصات مشتری از صفحه پرونده؛ هر تغییر در سابقه ثبت می‌شود (چک‌لیست بند ۷۸)."""
    from django.core.exceptions import ValidationError

    from dastyar.cases.operations import can_edit_case
    from dastyar.core.access import log_action

    if not can_edit_case(membership, case):
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    customer = case.customer
    changed = {}
    for field in EDITABLE_FIELDS:
        if field in data:
            new = (data[field] or "").strip()
            if field == "last_name_en":
                new = new.upper()
            if getattr(customer, field) != new:
                changed[field] = True
                setattr(customer, field, new)
    if not changed:
        return customer
    customer.full_clean()
    if customer.national_id and Customer.objects.filter(
        office=customer.office, national_id=normalize_digits(customer.national_id)
    ).exclude(pk=customer.pk).exists():
        raise ValidationError("این کد ملی برای مشتری دیگری در همین دفتر ثبت شده است.")
    customer.save()
    # مقادیر قبلی و جدید ثبت نمی‌شوند تا اطلاعات هویتی در سابقه تکرار نشود؛ فقط نام فیلدها.
    log_action(membership, "customer.updated", case, fields=sorted(changed))
    return customer
