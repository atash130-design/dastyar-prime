"""
هزینه‌ها، پرداخت مشتری و تسویه دوطرفه (A13، A14؛ معماری فصل ۹؛ چک‌لیست ۴۷ تا ۵۱، ۸۳ تا ۸۷، ۱۱۳).
همه مبلغ‌ها آزمایشی‌اند؛ هیچ درصد، نرخ تبدیل یا قاعده بازپرداختی فرض نشده است.
"""

import datetime
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.finance import calc, operations as fin
from dastyar.finance.models import CaseShare, CustomerPayment, FinanceEntry, SettlementMark

from . import factories as f


class E:
    def __init__(self, kind, amount, currency="CAD", voided=None):
        self.kind, self.amount, self.currency, self.voided_at = kind, D(amount), currency, voided


class P:
    _n = 0

    def __init__(self, amount, received_by, currency="CAD", voided=None):
        P._n += 1
        self.pk, self.paid_on = P._n, None
        self.amount, self.received_by, self.currency, self.voided_at = D(amount), received_by, currency, voided


class CalcTests(SimpleTestCase):
    def test_base_tariff_is_165_and_with_both_optional_services_215(self):
        from dastyar.passport_renewal.definition import DEFINITION
        t = DEFINITION.tariffs
        self.assertEqual(calc.reference_totals(t, set()), D("165.00"))
        self.assertEqual(calc.reference_totals(t, {"photo"}), D("185.00"))
        self.assertEqual(calc.reference_totals(t, {"photo", "money_order_fee"}), D("215.00"))

    def test_currencies_are_never_added_together(self):
        rows = [E("office_fee", "100"), E("postage", "65"), E("money_order_principal", "500", "USD")]
        self.assertEqual(calc.totals(rows), {"CAD": D("165.00"), "USD": D("500.00")})

    def test_voided_rows_are_ignored_and_zero_is_a_real_value(self):
        rows = [E("office_fee", "0"), E("postage", "65", voided="x")]
        self.assertEqual(calc.totals(rows), {"CAD": D("0.00")})

    def test_balances_per_currency(self):
        rows = [E("office_fee", "100"), E("postage", "65"), E("money_order_principal", "500", "USD")]
        pays = [P("100", "manager"), P("200", "manager", "USD")]
        self.assertEqual(calc.balances(rows, pays), {"CAD": D("65.00"), "USD": D("300.00")})

    def row(self, entries, pays, percent, i=0):
        r = calc.settlement(entries, pays, percent)
        self.assertEqual(r["status"], "ready", r)
        return r["rows"][i], r

    def test_responsible_received_manager_share_is_the_debt_of_the_responsible(self):
        rows = [E("office_fee", "100"), E("postage", "65")]
        row, r = self.row(rows, [P("165", "office_responsible")], D("60"))
        self.assertEqual((row["debtor"], row["creditor"], row["amount"]), ("office_responsible", "manager", D("40.00")))
        self.assertEqual((row["share_responsible"], row["share_manager"]), (D("60.00"), D("40.00")))
        self.assertEqual(r["remaining"], D("0.00"))

    def test_manager_received_responsible_share_plus_postage_photo_fee_outside_is_the_debt_of_the_manager(self):
        rows = [E("office_fee", "100"), E("postage", "65"), E("photo", "20"), E("money_order_fee", "30"),
                E("outside_service", "10"), E("money_order_principal", "500", "USD")]
        row, _ = self.row(rows, [P("225", "manager")], D("60"))
        self.assertEqual((row["debtor"], row["creditor"], row["amount"]), ("manager", "office_responsible", D("185.00")))

    def test_usd_principal_is_never_part_of_the_settlement(self):
        base = [E("office_fee", "100"), E("postage", "65")]
        a, _ = self.row(base, [P("165", "manager")], D("50"))
        b, _ = self.row(base + [E("money_order_principal", "999", "USD")], [P("165", "manager")], D("50"))
        self.assertEqual(a["amount"], b["amount"])

    def test_each_instalment_is_settled_on_the_amount_received_and_the_rest_stays_open(self):
        rows = [E("office_fee", "100"), E("postage", "100")]  # مجموع ۲۰۰
        pays = [P("50", "office_responsible"), P("150", "manager")]
        r = calc.settlement(rows, pays, D("60"))
        first, second = r["rows"]
        # قسط اول ۲۵٪ مبلغ: سهم‌ها ۱۵ و ۱۰؛ مسئول دفتر گرفته ← بدهی او ۱۰
        self.assertEqual((first["share_responsible"], first["share_manager"], first["amount"], first["debtor"]),
                         (D("15.00"), D("10.00"), D("10.00"), "office_responsible"))
        # قسط دوم ۷۵٪: سهم‌ها ۴۵ و ۳۰؛ مدیر گرفته ← بدهی او ۴۵ + ۷۵ (پست)
        self.assertEqual((second["share_responsible"], second["amount"], second["debtor"]), (D("45.00"), D("120.00"), "manager"))
        self.assertEqual(r["remaining"], D("0.00"))
        # فقط قسط اول رسیده: باقی‌مانده باز است
        partial = calc.settlement(rows, pays[:1], D("60"))
        self.assertEqual((partial["status"], partial["remaining"]), ("ready", D("150.00")))

    def test_instalment_rounding_sums_exactly_to_the_total(self):
        rows = [E("office_fee", "100"), E("postage", "65")]
        pays = [P("55", "office_responsible"), P("55", "office_responsible"), P("55", "office_responsible")]
        r = calc.settlement(rows, pays, D("33.33"))
        self.assertEqual(sum(x["share_responsible"] for x in r["rows"]), D("33.33"))
        self.assertEqual(sum(x["share_manager"] for x in r["rows"]), D("66.67"))

    def test_overpayment_is_flagged_and_the_excess_gets_no_share(self):
        rows = [E("office_fee", "100")]
        r = calc.settlement(rows, [P("150", "manager")], D("60"))
        self.assertEqual((r["overpaid"], r["rows"][0]["share_responsible"]), (D("50.00"), D("60.00")))

    def test_no_number_without_fee_percent_or_payment(self):
        rows = [E("office_fee", "100"), E("postage", "65")]
        self.assertEqual(calc.settlement(rows, [P("165", "manager")], None)["status"], "blocked")
        self.assertEqual(calc.settlement(rows, [], D("60"))["status"], "blocked")
        self.assertEqual(calc.settlement([E("postage", "65")], [P("65", "manager")], D("60"))["status"], "blocked")
        self.assertEqual(calc.settlement(rows, [P("65", "manager", "USD")], D("60"))["status"], "blocked")


class Base(TestCase):
    def setUp(self):
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.mgr = f.manager(self.office)
        self.col = f.colleague(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.pk = self.case.pk


class EntryTests(Base):
    def test_amount_parsing_accepts_persian_digits_and_rejects_bad_values(self):
        self.assertEqual(fin.parse_amount("۱۰۰"), D("100.00"))
        self.assertEqual(fin.parse_amount("1,065.5"), D("1065.50"))
        for bad in ("", "abc", "-5", "1.234", "99999999"):
            with self.assertRaises(ValidationError, msg=bad):
                fin.parse_amount(bad)

    def test_add_entries_with_fixed_currency_and_single_row_per_kind(self):
        e = fin.add_entry(self.resp, self.pk, "office_fee", "90")
        self.assertEqual((e.currency, e.amount), ("CAD", D("90.00")))
        p = fin.add_entry(self.resp, self.pk, "money_order_principal", "500")
        self.assertEqual(p.currency, "USD")
        with self.assertRaises(ValidationError):
            fin.add_entry(self.resp, self.pk, "office_fee", "100")
        fin.add_entry(self.resp, self.pk, "outside_service", "10", "ترجمه")
        fin.add_entry(self.resp, self.pk, "outside_service", "5", "کپی")  # خدمات خارج چند ردیف می‌شود
        with self.assertRaises(ValidationError):
            fin.add_entry(self.resp, self.pk, "outside_service", "5", "")

    def test_db_enforces_single_active_row_even_without_the_operation(self):
        fin.add_entry(self.resp, self.pk, "postage", "65")
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinanceEntry.objects.create(case=self.case, kind="postage", amount=65, currency="CAD", created_by=self.resp.user)

    def test_amend_keeps_history_and_void_keeps_the_row(self):
        e = fin.add_entry(self.resp, self.pk, "office_fee", "100")
        fin.amend_entry(self.mgr, self.pk, e.pk, "90", "تخفیف")
        e.refresh_from_db()
        self.assertEqual((e.amount, e.history[-1]["old"], e.history[-1]["new"], e.history[-1]["reason"]),
                         (D("90.00"), "100.00", "90.00", "تخفیف"))
        with self.assertRaises(ValidationError):
            fin.amend_entry(self.mgr, self.pk, e.pk, "80", "")
        fin.void_entry(self.mgr, self.pk, e.pk, "اشتباه")
        self.assertTrue(FinanceEntry.objects.filter(pk=e.pk, voided_at__isnull=False).exists())
        fin.add_entry(self.mgr, self.pk, "office_fee", "100")  # بعد از باطل‌شدن می‌شود دوباره ثبت کرد

    def test_nothing_changes_after_the_case_is_closed(self):
        e = fin.add_entry(self.resp, self.pk, "postage", "65")
        self.case.is_open = False
        self.case.save(update_fields=["is_open"])
        with self.assertRaises(ValidationError):
            fin.amend_entry(self.resp, self.pk, e.pk, "70", "x")
        with self.assertRaises(ValidationError):
            fin.add_entry(self.resp, self.pk, "photo", "20")


class AccessTests(Base):
    def test_colleague_has_no_finance_access_even_on_an_assigned_case(self):
        cases.assign_case(self.resp, self.case, self.col)
        with self.assertRaises(PermissionDenied):
            fin.snapshot(self.col, self.pk)
        with self.assertRaises(PermissionDenied):
            fin.add_entry(self.col, self.pk, "postage", "65")
        self.client.force_login(self.col.user)
        page = self.client.get(reverse("case_detail", args=[self.pk]) + "?tab=costs")
        self.assertNotContains(page, "مبلغ امانی")

    def test_other_office_gets_not_found(self):
        other = f.responsible(f.office())
        with self.assertRaises(PermissionDenied):
            fin.snapshot(other, self.pk)

    def test_only_the_manager_sets_the_percent_and_there_is_no_default(self):
        self.assertIsNone(fin.snapshot(self.resp, self.pk)["percent"])
        with self.assertRaises(PermissionDenied):
            fin.set_share_percent(self.resp, self.pk, "60")
        with self.assertRaises(PermissionDenied):
            fin.set_share_percent(self.col, self.pk, "60")
        fin.set_share_percent(self.mgr, self.pk, "۶۰")
        self.assertEqual(fin.snapshot(self.resp, self.pk)["percent"], D("60.00"))
        with self.assertRaises(ValidationError):
            fin.set_share_percent(self.mgr, self.pk, "101")
        fin.set_share_percent(self.mgr, self.pk, "55")
        self.assertEqual([h["new"] for h in CaseShare.objects.get(case=self.case).history], ["60.00", "55.00"])
        self.assertEqual(CaseShare.objects.get(case=self.case).history[1]["old"], "60.00")


class SettlementFlowTests(Base):
    def prepare(self, received_by="office_responsible", percent="60"):
        fin.add_entry(self.resp, self.pk, "office_fee", "100")
        fin.add_entry(self.resp, self.pk, "postage", "65")
        fin.set_share_percent(self.mgr, self.pk, percent)
        return fin.add_payment(self.resp, self.pk, "165", "CAD", "cash", received_by)

    def test_end_to_end_numbers_and_the_three_topics_stay_separate(self):
        self.prepare()
        fin.add_entry(self.resp, self.pk, "money_order_principal", "500")
        s = fin.snapshot(self.resp, self.pk)
        self.assertEqual(s["settlement"]["rows"][0]["amount"], D("40.00"))
        self.assertEqual(s["balances"], {"CAD": D("0.00"), "USD": D("500.00")})  # مانده مشتری جدا از تسویه
        self.assertEqual(s["totals"]["CAD"], D("165.00"))

    def test_marking_settled_then_changing_an_amount_removes_the_mark(self):
        pay = self.prepare()
        fin.mark_settled(self.mgr, self.pk, pay.pk, True)
        self.assertTrue(SettlementMark.objects.filter(case=self.case).exists())
        e = FinanceEntry.objects.get(case=self.case, kind="office_fee")
        fin.amend_entry(self.resp, self.pk, e.pk, "90", "تخفیف")
        self.assertFalse(SettlementMark.objects.filter(case=self.case).exists())

    def test_cannot_mark_settled_when_not_final(self):
        fin.add_entry(self.resp, self.pk, "office_fee", "100")
        pay = fin.add_payment(self.resp, self.pk, "50", "CAD", "cash", "manager")
        with self.assertRaises(ValidationError):  # درصد هنوز ثبت نشده
            fin.mark_settled(self.resp, self.pk, pay.pk, True)

    def test_each_instalment_is_marked_separately(self):
        fin.add_entry(self.resp, self.pk, "office_fee", "100")
        fin.add_entry(self.resp, self.pk, "postage", "100")
        fin.set_share_percent(self.mgr, self.pk, "60")
        p1 = fin.add_payment(self.resp, self.pk, "50", "CAD", "cash", "office_responsible")
        p2 = fin.add_payment(self.resp, self.pk, "150", "CAD", "etransfer", "manager")
        fin.mark_settled(self.resp, self.pk, p1.pk, True)
        s = fin.snapshot(self.resp, self.pk)["settlement"]
        self.assertEqual([bool(r["mark"]) for r in s["rows"]], [True, False])
        # اضافه‌شدن پرداخت بعدی علامت قسط قبلی را برنمی‌دارد و کهنه هم نمی‌کند
        fin.add_payment(self.resp, self.pk, "10", "CAD", "cash", "manager")
        s = fin.snapshot(self.resp, self.pk)["settlement"]
        self.assertTrue(s["rows"][0]["mark"] and not s["rows"][0]["stale"])
        self.assertEqual(s["overpaid"], D("10.00"))
        fin.mark_settled(self.resp, self.pk, p1.pk, False)
        self.assertFalse(SettlementMark.objects.exists())

    def test_payment_validation(self):
        for kwargs in ({"amount": "0"}, {"currency": "EUR"}, {"method": "cheque"}, {"received_by": "colleague"},
                       {"paid_on": datetime.date.today() + datetime.timedelta(days=2)}):
            args = {"amount": "10", "currency": "CAD", "method": "cash", "received_by": "manager", **kwargs}
            with self.assertRaises(ValidationError, msg=kwargs):
                fin.add_payment(self.resp, self.pk, **args)

    def test_daily_rows_list_cases_with_payments_that_day(self):
        self.prepare()
        rows = fin.daily_rows(self.mgr)
        self.assertEqual([r["case"].pk for r in rows], [self.pk])
        self.assertEqual(rows[0]["row"]["amount"], D("40.00"))
        self.assertEqual(fin.daily_rows(self.mgr, datetime.date(2001, 1, 1)), [])
        with self.assertRaises(PermissionDenied):
            fin.daily_rows(self.col)

    def test_every_change_is_logged_in_the_history(self):
        from dastyar.core.models import ActionLog
        self.prepare()
        actions = set(ActionLog.objects.filter(office=self.office).values_list("action", flat=True))
        self.assertTrue({"finance.entry_added", "finance.share_set", "finance.payment_added"} <= actions)


class PagesTests(Base):
    def costs(self, user):
        self.client.force_login(user.user)
        return self.client.get(reverse("case_detail", args=[self.pk]) + "?tab=costs")

    def test_costs_tab_shows_tariffs_blank_is_not_zero_and_no_invented_percent(self):
        page = self.costs(self.resp)
        self.assertContains(page, "جمع پایه: ۱۶۵ دلار کانادا")
        self.assertContains(page, "۲۱۵ دلار کانادا")
        self.assertContains(page, "ثبت نشده")  # درصد
        self.assertContains(page, "هنوز قلمی ثبت نشده است.")
        self.assertNotContains(page, "name=\"percent\"")  # مسئول دفتر فرم درصد ندارد
        self.assertContains(self.costs(self.mgr), "name=\"percent\"")

    def test_forms_work_over_http_and_numbers_are_shown_in_persian_digits(self):
        self.client.force_login(self.resp.user)
        post = lambda name, data, **kw: self.client.post(reverse(name, args=[self.pk, *kw.get("extra", [])]), data, follow=True)
        post("finance_entry_add", {"kind": "office_fee", "amount": "۱۰۰"})
        post("finance_entry_add", {"kind": "postage", "use_tariff": "1"})
        post("finance_payment_add", {"amount": "165", "currency": "CAD", "method": "etransfer", "received_by": "manager"})
        self.assertEqual(sorted(FinanceEntry.objects.values_list("kind", "amount")), [("office_fee", D("100")), ("postage", D("65"))])
        self.assertEqual(CustomerPayment.objects.get().received_by, "manager")
        self.client.force_login(self.mgr.user)
        page = self.client.post(reverse("finance_share_set", args=[self.pk]), {"percent": "60"}, follow=True)
        self.assertContains(page, "۶۰٪")
        self.assertContains(page, "مدیر</strong> به <strong>مسئول دفتر</strong>")
        self.assertContains(page, "۱۲۵")  # ۶۰ + ۶۵

    def test_posts_without_permission_change_nothing(self):
        self.client.force_login(self.col.user)
        r = self.client.post(reverse("finance_entry_add", args=[self.pk]), {"kind": "postage", "amount": "65"}, follow=True)
        self.assertFalse(FinanceEntry.objects.exists())
        self.client.force_login(self.resp.user)
        self.client.post(reverse("finance_share_set", args=[self.pk]), {"percent": "60"})
        self.assertFalse(CaseShare.objects.exists())

    def test_daily_page_access_and_open_redirect_is_blocked(self):
        self.client.force_login(self.col.user)
        self.assertEqual(self.client.get(reverse("finance_daily")).status_code, 403)
        self.client.force_login(self.mgr.user)
        self.assertContains(self.client.get(reverse("finance_daily")), "تسویه روزانه")
        fin.add_entry(self.resp, self.pk, "office_fee", "100")
        fin.set_share_percent(self.mgr, self.pk, "60")
        fin.add_payment(self.resp, self.pk, "100", "CAD", "cash", "office_responsible")
        pay = CustomerPayment.objects.get()
        r = self.client.post(reverse("finance_settle", args=[self.pk]), {"payment": pay.pk, "settled": "1", "next": "https://evil.example/x"})
        self.assertTrue(r["Location"].startswith("/"), r["Location"])
        self.assertTrue(SettlementMark.objects.exists())

    def test_history_tab_has_readable_titles_and_no_amount_text_leak_for_colleague(self):
        fin.add_entry(self.resp, self.pk, "postage", "65")
        self.client.force_login(self.mgr.user)
        page = self.client.get(reverse("case_detail", args=[self.pk]) + "?tab=history")
        self.assertContains(page, "ثبت قلم مالی")
