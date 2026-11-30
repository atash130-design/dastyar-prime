"""
داده نمایشی کاملاً ساختگی برای محیط آزمایشی. هرگز روی محیط واقعی اجرا نشود.
نام‌های کاربری عنوان نقش‌اند، نه نام شخص.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from dastyar.cases import operations as cases
from dastyar.core.models import Membership, Office, Role
from dastyar.customers.models import Customer
from dastyar.documents.operations import publish_suggested_template
from dastyar.passport_renewal.definition import SERVICE_CODE
from dastyar.services.models import OfficeService, Service

DEMO_PASSWORD = "demo-Pass-2026"

SAMPLE_CUSTOMERS = [
    ("آزمون", "نمونه‌یک", "AZMOON", "SAMPLEONE"),
    ("فرضی", "نمونه‌دو", "FARZI", "SAMPLETWO"),
    ("ساختگی", "نمونه‌سه", "SAKHTEGI", "SAMPLETHREE"),
]


class Command(BaseCommand):
    help = "ساخت یک دفتر نمایشی با داده ساختگی (فقط محیط آزمایشی)"

    def add_arguments(self, parser):
        parser.add_argument("--yes-this-is-a-test-environment", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        if not opts["yes_this_is_a_test_environment"]:
            raise CommandError("فقط در محیط آزمایشی: --yes-this-is-a-test-environment")
        User = get_user_model()
        office, _ = Office.objects.get_or_create(title="دفتر نمایشی")
        service = Service.objects.get(code=SERVICE_CODE)
        OfficeService.objects.update_or_create(office=office, service=service, defaults={"is_enabled": True})
        members = {}
        for username, role in (
            ("office-responsible", Role.OFFICE_RESPONSIBLE),
            ("manager", Role.MANAGER),
            ("colleague", Role.COLLEAGUE),
        ):
            user, created = User.objects.get_or_create(username=f"demo-{username}")
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            members[role], _ = Membership.objects.get_or_create(office=office, user=user, defaults={"role": role})
        if not office.document_templates.exists():
            publish_suggested_template(members[Role.MANAGER], service)
        resp = members[Role.OFFICE_RESPONSIBLE]
        for fa_first, fa_last, en_first, en_last in SAMPLE_CUSTOMERS:
            customer, _ = Customer.objects.get_or_create(
                office=office, last_name_en=en_last,
                defaults={"first_name_fa": fa_first, "last_name_fa": fa_last, "first_name_en": en_first,
                          "latin_name_source": Customer.LATIN_FROM_PASSPORT_ENTRY,
                          "phone_mobile": "416-555-01" + str(len(fa_last))},
            )
            cases.open_case(resp, customer, service)
        self.stdout.write(self.style.SUCCESS(
            f"دفتر نمایشی آماده است. کاربران: demo-office-responsible، demo-manager، demo-colleague — رمز: {DEMO_PASSWORD}"
        ))
