"""
آزمون A25: افزودن یک خدمت فرضی و غیرعملیاتی بدون تغییر هسته.
خدمت فرضی فقط در حافظه آزمون ثبت می‌شود و هیچ خدمت واقعی خارج از فاز اول فعال نمی‌شود.
"""

from django.core.exceptions import PermissionDenied
from django.test import TestCase

from dastyar.cases import operations as ops
from dastyar.documents.operations import publish_template
from dastyar.passport_renewal.definition import WORKFLOW as PASSPORT_WORKFLOW
from dastyar.services import registry
from dastyar.services.models import OfficeService, Service
from dastyar.services.registry import ServiceDefinition, Workflow, WorkflowStatus

from . import factories as f

FAKE_CODE = "test-fictional-service"
FAKE = ServiceDefinition(
    code=FAKE_CODE,
    title="خدمت فرضی آزمون",
    workflow=Workflow(
        statuses=(WorkflowStatus("draft", "پیش‌نویس"), WorkflowStatus("done", "پایان")),
        initial="draft",
        closed="done",
    ),
)


class A25ExtensibilityTests(TestCase):
    def setUp(self):
        registry.register(FAKE)
        self.addCleanup(registry.unregister, FAKE_CODE)
        self.fake_service = Service.objects.create(code=FAKE_CODE, title=FAKE.title, is_active=True)

    def test_new_service_uses_shared_core_with_its_own_workflow(self):
        o = f.office()
        OfficeService.objects.create(office=o, service=self.fake_service, is_enabled=True)
        # الگوی مستقل مدارک برای خدمت فرضی، بدون اثر بر الگوی گذرنامه
        publish_template(
            f.manager(o), self.fake_service,
            [{"code": "fake_doc", "title": "مدرک فرضی", "required": True, "multi_page": False}],
        )
        r = f.responsible(o)
        cust = f.customer(o, "DELTA", "دلتا")
        passport_case, _ = ops.open_case(r, cust, f.passport_service())
        fake_case, _ = ops.open_case(r, cust, self.fake_service)
        # شمارنده مشترک دفتر، گردش کار مستقل
        self.assertEqual(fake_case.number, "دلتا-0002")
        self.assertEqual(fake_case.status, "draft")
        fake_case = ops.approve_status_change(r, fake_case, "done")
        self.assertFalse(fake_case.is_open)
        # پرونده گذرنامه و گردش کارش دست‌نخورده
        passport_case.refresh_from_db()
        self.assertEqual(passport_case.status, "new")
        self.assertEqual(len(PASSPORT_WORKFLOW.statuses), 7)
        self.assertEqual(fake_case.documents.count(), 1)
        self.assertEqual(passport_case.documents.count(), 7)

    def test_disabled_service_blocked_by_direct_call(self):
        o = f.office()  # خدمت فرضی برای این دفتر فعال نشده
        r = f.responsible(o)
        with self.assertRaises(PermissionDenied):
            ops.open_case(r, f.customer(o), self.fake_service)

    def test_enabling_in_one_office_does_not_affect_another(self):
        o1, o2 = f.office(), f.office()
        OfficeService.objects.create(office=o1, service=self.fake_service, is_enabled=True)
        publish_template(
            f.manager(o1), self.fake_service,
            [{"code": "fake_doc", "title": "مدرک فرضی", "required": True, "multi_page": False}],
        )
        ops.open_case(f.responsible(o1), f.customer(o1), self.fake_service)
        with self.assertRaises(PermissionDenied):
            ops.open_case(f.responsible(o2), f.customer(o2), self.fake_service)
