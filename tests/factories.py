"""داده آزمایشی ساختگی. هیچ اطلاعات واقعی یا نام شخص واقعی در آن نیست."""

import itertools

from django.contrib.auth import get_user_model

from dastyar.core.models import Membership, Office, Role
from dastyar.customers.models import Customer
from dastyar.passport_renewal.definition import SERVICE_CODE
from dastyar.services.models import OfficeService, Service

_seq = itertools.count(1)


def office(title=None, enable_passport=True, publish_template=True):
    o = Office.objects.create(title=title or f"دفتر آزمایشی {next(_seq)}")
    if enable_passport:
        OfficeService.objects.create(office=o, service=passport_service(), is_enabled=True)
        if publish_template:
            from dastyar.documents.operations import publish_suggested_template

            publish_suggested_template(manager(o), passport_service())
    return o


def passport_service():
    return Service.objects.get(code=SERVICE_CODE)


def member(office, role):
    user = get_user_model().objects.create_user(username=f"test-user-{next(_seq)}", password="x-Test-Pass-123")
    return Membership.objects.create(office=office, user=user, role=role)


def responsible(office):
    return member(office, Role.OFFICE_RESPONSIBLE)


def manager(office):
    return member(office, Role.MANAGER)


def colleague(office):
    return member(office, Role.COLLEAGUE)


def national_id(prefix):
    """ساخت کد ملی ساختگی معتبر از ۹ رقم اول."""
    prefix = str(prefix).zfill(9)[:9]
    r = sum(int(prefix[i]) * (10 - i) for i in range(9)) % 11
    return prefix + str(r if r < 2 else 11 - r)


def customer(office, last_name_en="TESTSURNAME", last_name_fa="خانوادگی‌آزمایشی"):
    n = next(_seq)
    return Customer.objects.create(
        office=office,
        first_name_fa="نام‌آزمایشی",
        last_name_fa=last_name_fa,
        first_name_en=f"TESTNAME{n}",
        last_name_en=last_name_en,
        # مشتری عادی: نام انگلیسی هنگام تشکیل پرونده از گذرنامه وارد شده است
        latin_name_source=Customer.LATIN_FROM_PASSPORT_ENTRY,
    )
