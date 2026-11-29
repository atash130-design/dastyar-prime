"""
آزمون‌های پذیرش قدم اول (هسته مشترک).
شماره‌های A مطابق فصل ۱۳ سند معماری ۱.۳.
"""

from concurrent.futures import ThreadPoolExecutor

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from dastyar.cases import operations as ops
from dastyar.cases.models import Case
from dastyar.core.models import DEFAULT_THEME, ActionLog, UserTheme
from dastyar.passport_renewal.definition import WORKFLOW

from . import factories as f


class A01OfficeIsolationTests(TestCase):
    def test_numbering_is_independent_per_office(self):
        o1, o2 = f.office(), f.office()
        r1, r2 = f.responsible(o1), f.responsible(o2)
        c1, _ = ops.open_case(r1, f.customer(o1, "ALPHA", "احمدی"), f.passport_service())
        c2, _ = ops.open_case(r2, f.customer(o2, "ALPHA", "احمدی"), f.passport_service())
        self.assertEqual(c1.number, "احمدی-0001")
        self.assertEqual(c2.number, "احمدی-0001")
        self.assertNotEqual(c1.pk, c2.pk)

    def test_counter_is_office_wide_not_per_surname_and_never_zero(self):
        o = f.office()
        r = f.responsible(o)
        a, _ = ops.open_case(r, f.customer(o, "ALPHA", "احمدی"), f.passport_service())
        b, _ = ops.open_case(r, f.customer(o, "BETA", "میرزایی راد"), f.passport_service())
        self.assertEqual((a.sequence, b.sequence), (1, 2))
        # نام خانوادگی دوقسمتی با فاصله خودش می‌ماند (جواب CTO دور سوم)
        self.assertEqual(b.number, "میرزایی راد-0002")

    def test_latin_surname_when_no_persian_name_and_large_counter(self):
        o = f.office()
        r = f.responsible(o)
        c, _ = ops.open_case(r, f.customer(o, "VAN DER BERG", ""), f.passport_service())
        self.assertEqual(c.number, "VAN DER BERG-0001")
        self.assertEqual(ops.format_case_number("احمدی", 10000), "احمدی-10000")

    def test_user_cannot_see_other_office_cases(self):
        o1, o2 = f.office(), f.office()
        r1, r2 = f.responsible(o1), f.responsible(o2)
        c1, _ = ops.open_case(r1, f.customer(o1), f.passport_service())
        self.assertFalse(ops.visible_cases(r2).filter(pk=c1.pk).exists())
        with self.assertRaises(PermissionDenied):
            ops.get_case(r2, c1.pk)

    def test_cannot_open_case_for_other_office_customer(self):
        o1, o2 = f.office(), f.office()
        with self.assertRaises(PermissionDenied):
            ops.open_case(f.responsible(o2), f.customer(o1), f.passport_service())


class A02RoleAccessTests(TestCase):
    def setUp(self):
        self.o = f.office()
        self.resp = f.responsible(self.o)
        self.mgr = f.manager(self.o)
        self.col = f.colleague(self.o)
        self.case, _ = ops.open_case(self.resp, f.customer(self.o), f.passport_service())

    def test_full_access_roles_see_all_cases(self):
        self.assertTrue(ops.visible_cases(self.resp).filter(pk=self.case.pk).exists())
        self.assertTrue(ops.visible_cases(self.mgr).filter(pk=self.case.pk).exists())

    def test_colleague_sees_only_assigned(self):
        self.assertFalse(ops.visible_cases(self.col).exists())
        with self.assertRaises(PermissionDenied):
            ops.update_note(self.col, self.case, "x")
        ops.assign_case(self.resp, self.case, self.col)
        self.assertTrue(ops.visible_cases(self.col).filter(pk=self.case.pk).exists())
        ops.update_note(self.col, self.case, "یادداشت آزمایشی")
        ops.unassign_case(self.resp, self.case, self.col)
        self.assertFalse(ops.visible_cases(self.col).exists())

    def test_only_office_responsible_approves_steps(self):
        for m in (self.mgr, self.col):
            with self.assertRaises(PermissionDenied):
                ops.approve_status_change(m, self.case, "awaiting_documents")
        ops.approve_status_change(self.resp, self.case, "awaiting_documents")

    def test_colleague_cannot_assign(self):
        with self.assertRaises(PermissionDenied):
            ops.assign_case(self.col, self.case, self.col)

    def test_inactive_membership_is_denied(self):
        from dastyar.core.access import get_membership

        self.col.is_active = False
        self.col.save()
        with self.assertRaises(PermissionDenied):
            get_membership(self.col.user, self.o)


class A03DuplicatePreventionTests(TestCase):
    def test_second_open_returns_existing(self):
        o = f.office()
        r = f.responsible(o)
        cust = f.customer(o)
        first, created1 = ops.open_case(r, cust, f.passport_service())
        again, created2 = ops.open_case(r, cust, f.passport_service())
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(first.pk, again.pk)
        self.assertEqual(Case.objects.count(), 1)

    def test_duplicate_out_of_scope_reveals_nothing(self):
        o = f.office()
        r = f.responsible(o)
        cust = f.customer(o)
        ops.open_case(r, cust, f.passport_service())
        # همکار اجازه تشکیل پرونده ندارد؛ پس مستقیماً قاعده پنهان‌سازی بررسی می‌شود.
        col = f.colleague(o)
        existing = Case.objects.get()
        with self.assertRaises(ops.DuplicateCaseOutOfScope) as ctx:
            ops._return_existing(col, existing)
        self.assertNotIn(existing.number, ctx.exception.message)


class A03ConcurrentDuplicateTests(TransactionTestCase):
    # بعد از هر آزمون جنگو جدول‌ها را خالی می‌کند، از جمله ردیف خدمت‌هایی که مهاجرت ساخته؛ این داده را برمی‌گرداند
    serialized_rollback = True

    def test_concurrent_double_click_creates_one_case(self):
        o = f.office()
        r = f.responsible(o)
        cust = f.customer(o)
        service = f.passport_service()

        def attempt(_):
            try:
                case, _created = ops.open_case(r, cust, service)
                return case.pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = set(pool.map(attempt, range(8)))
        self.assertEqual(len(ids), 1)
        self.assertEqual(Case.objects.filter(customer=cust).count(), 1)


class A04ReturningCustomerTests(TestCase):
    def test_new_case_after_close_gets_new_number_same_customer(self):
        o = f.office()
        r = f.responsible(o)
        cust = f.customer(o, "GAMMA", "گاما")
        case, _ = ops.open_case(r, cust, f.passport_service())
        for code in WORKFLOW.codes()[1:]:
            case = ops.approve_status_change(r, case, code)
        self.assertFalse(case.is_open)
        second, created = ops.open_case(r, cust, f.passport_service())
        self.assertTrue(created)
        self.assertEqual(second.customer_id, cust.pk)
        self.assertEqual(second.number, "گاما-0002")


class A15WorkflowTests(TestCase):
    def test_seven_statuses_in_order_and_no_skipping(self):
        self.assertEqual(len(WORKFLOW.statuses), 7)
        o = f.office()
        r = f.responsible(o)
        case, _ = ops.open_case(r, f.customer(o), f.passport_service())
        self.assertEqual(case.status_title, "جدید")
        with self.assertRaises(ValidationError):
            ops.approve_status_change(r, case, "closed")
        for code in WORKFLOW.codes()[1:]:
            case = ops.approve_status_change(r, case, code)
        self.assertEqual(case.status_title, "بسته‌شده")
        self.assertEqual(case.status_approvals.count(), 6)
        self.assertTrue(ActionLog.objects.filter(action="case.status_changed").count() == 6)

    def test_action_log_is_append_only(self):
        o = f.office()
        r = f.responsible(o)
        ops.open_case(r, f.customer(o), f.passport_service())
        log = ActionLog.objects.get(action="case.created")
        self.assertEqual(log.role, "office_responsible")
        with self.assertRaises(ValueError):
            log.save()
        with self.assertRaises(ValueError):
            log.delete()


class A20ThemeTests(TestCase):
    def test_defaults_and_reset(self):
        o = f.office()
        m = f.colleague(o)
        theme = UserTheme.objects.create(user=m.user, primary="#123456")
        theme.full_clean()
        theme.reset()
        self.assertEqual(theme.primary, DEFAULT_THEME["primary"])
        self.assertEqual(DEFAULT_THEME, {"primary": "#176A5B", "background": "#F4F6F5", "text": "#243D42"})

    def test_invalid_hex_rejected(self):
        o = f.office()
        theme = UserTheme(user=f.colleague(o).user, primary="red")
        with self.assertRaises(ValidationError):
            theme.full_clean()


class A24TechnologyTests(TestCase):
    def test_database_is_postgresql(self):
        self.assertEqual(connection.vendor, "postgresql")
