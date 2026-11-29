"""داده آزمایشی ساختگی. هیچ اطلاعات واقعی یا نام شخص واقعی در آن نیست."""

import itertools

from django.contrib.auth import get_user_model

from dastyar.core.models import Membership, Office, Role
from dastyar.customers.models import Customer
from dastyar.passport_renewal.definition import SERVICE_CODE
from dastyar.services.models import OfficeService, Service

_seq = itertools.count(1)


def office(title=None, enable_passport=True):
    o = Office.objects.create(title=title or f"دفتر آزمایشی {next(_seq)}")
    if enable_passport:
        OfficeService.objects.create(office=o, service=passport_service(), is_enabled=True)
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


def customer(office, last_name_en="TESTSURNAME"):
    n = next(_seq)
    return Customer.objects.create(
        office=office,
        first_name_fa="نام‌آزمایشی",
        last_name_fa="خانوادگی‌آزمایشی",
        first_name_en=f"TESTNAME{n}",
        last_name_en=last_name_en,
    )
