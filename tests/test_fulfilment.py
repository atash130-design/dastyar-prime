"""ثبت میخک، ارسال UPS، رفع نقص، پیگیری و بستن پرونده (A15، A16؛ چک‌لیست ۵۲ تا ۵۶، ۵۹، ۷۹، ۸۰، ۱۱۰، ۱۱۱)."""

import datetime
import shutil
import tempfile

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from dastyar.cases import operations as cases
from dastyar.fulfilment import operations as ops
from dastyar.fulfilment.models import FollowUp, Shipment

from . import factories as f
from .test_info_block import jpeg, passport_image

STEPS = ["awaiting_documents", "documents_complete", "ready_form_001", "ready_mikhak", "sent", "closed"]


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-ful-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.col = f.colleague(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.pk = self.case.pk
        self.today = timezone.localdate()

    def advance(self, to):
        for s in STEPS[: STEPS.index(to) + 1]:
            if s == "ready_mikhak":
                f.confirmed_form_version(self.resp, self.case)
            self.case.refresh_from_db()
            if self.case.status != s:
                cases.approve_status_change(self.resp, self.case, s)

    def receipt(self, code="TRK-12345"):
        return ops.save_receipt(self.resp, self.pk, SimpleUploadedFile("r.jpg", jpeg(passport_image())), code)


class ReceiptTests(Base):
    def test_saving_the_receipt_adds_the_tracking_code_but_keeps_number_and_status(self):
        number = self.case.number
        self.advance("ready_mikhak")
        self.receipt()
        self.case.refresh_from_db()
        self.assertEqual((self.case.number, self.case.status, self.case.tracking_code), (number, "ready_mikhak", "TRK-12345"))
        self.assertEqual(self.case.display_name, f"{number} (TRK-12345)")
        fu = FollowUp.objects.get(case=self.case)
        self.assertEqual((fu.due_date, fu.source), (self.today, "receipt"))

    def test_receipt_needs_a_code_and_a_file_and_can_be_corrected_without_a_new_file(self):
        with self.assertRaises(ValidationError):
            ops.save_receipt(self.resp, self.pk, None, "X")
        with self.assertRaises(ValidationError):
            ops.save_receipt(self.resp, self.pk, SimpleUploadedFile("r.jpg", jpeg(passport_image())), "  ")
        self.receipt()
        ops.save_receipt(self.resp, self.pk, None, "TRK-99999")
        self.case.refresh_from_db()
        self.assertEqual(self.case.tracking_code, "TRK-99999")
        self.assertEqual(FollowUp.objects.filter(case=self.case).count(), 1)  # پیگیری دوباره ساخته نشد

    def test_bad_file_type_is_refused(self):
        with self.assertRaises(ValidationError):
            ops.save_receipt(self.resp, self.pk, SimpleUploadedFile("r.exe", b"MZ" + b"0" * 100), "X")


class ShipmentAndWorkflowTests(Base):
    def test_initial_shipment_needs_receipt_and_speed_and_creates_the_issuance_followup(self):
        with self.assertRaises(ValidationError):
            ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")
        self.receipt()
        with self.assertRaises(ValidationError):
            ops.record_shipment(self.resp, self.pk, "initial", "1Z")  # عادی یا فوری مشخص نیست
        ops.record_shipment(self.resp, self.pk, "initial", "1Z999", speed="normal")
        fu = FollowUp.objects.get(case=self.case, source="shipment_initial")
        self.assertEqual(fu.due_date, self.today + datetime.timedelta(days=28))
        self.assertTrue(FollowUp.objects.get(case=self.case, source="receipt").done_at)
        with self.assertRaises(ValidationError):  # دوبار ثبت نمی‌شود
            ops.record_shipment(self.resp, self.pk, "initial", "1Z999", speed="normal")

    def test_urgent_has_a_shorter_followup(self):
        self.receipt()
        ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="urgent")
        self.assertEqual(FollowUp.objects.get(source="shipment_initial").due_date, self.today + datetime.timedelta(days=7))

    def test_sent_status_only_after_a_real_shipment_and_closed_only_after_the_new_passport_shipment(self):
        self.advance("ready_mikhak")
        with self.assertRaises(ValidationError) as e:
            cases.approve_status_change(self.resp, self.case, "sent")
        self.assertIn("ارسال واقعی", str(e.exception))
        self.receipt()
        ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")
        cases.approve_status_change(self.resp, self.case, "sent")
        self.case.refresh_from_db()
        self.assertTrue(self.case.is_open)  # ارسال بسته اولیه پرونده را نمی‌بندد
        with self.assertRaises(ValidationError):
            cases.approve_status_change(self.resp, self.case, "closed")
        with self.assertRaises(ValidationError):  # شماره رهگیری ارسال گذرنامه جدید لازم است
            ops.record_shipment(self.resp, self.pk, "new_passport", "")
        ops.record_shipment(self.resp, self.pk, "new_passport", "1Z-NEW")
        self.assertEqual(FollowUp.objects.get(source="shipment_new").due_date, self.today)
        cases.approve_status_change(self.resp, self.case, "closed")
        self.case.refresh_from_db()
        self.assertFalse(self.case.is_open)

    def test_closing_still_needs_the_office_responsible_approval(self):
        self.advance("ready_mikhak")
        self.receipt()
        ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")
        cases.approve_status_change(self.resp, self.case, "sent")
        ops.record_shipment(self.resp, self.pk, "new_passport", "1Z-NEW")
        with self.assertRaises(PermissionDenied):
            cases.approve_status_change(self.col, self.case, "closed")

    def test_new_passport_before_initial_is_refused_and_voiding_initial_after_sent_is_refused(self):
        with self.assertRaises(ValidationError):
            ops.record_shipment(self.resp, self.pk, "new_passport", "1Z")
        self.advance("ready_mikhak")
        self.receipt()
        s = ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")
        cases.approve_status_change(self.resp, self.case, "sent")
        with self.assertRaises(ValidationError):
            ops.void_shipment(self.resp, self.pk, s.pk, "اشتباه")

    def test_future_dates_and_closed_cases_are_refused(self):
        self.receipt()
        with self.assertRaises(ValidationError):
            ops.record_shipment(self.resp, self.pk, "initial", "1Z", self.today + datetime.timedelta(days=3), "normal")
        self.case.is_open = False
        self.case.save(update_fields=["is_open"])
        with self.assertRaises(ValidationError):
            ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")


class LetterAndFollowupTests(Base):
    def test_letter_is_saved_with_its_type_and_makes_a_same_day_followup(self):
        letter = ops.add_letter(self.resp, self.pk, "mikhak_deficiency", None, "عکس واضح نیست",
                                SimpleUploadedFile("n.jpg", jpeg(passport_image())))
        self.assertEqual((letter.kind, letter.file is not None), ("mikhak_deficiency", True))
        fu = FollowUp.objects.get(source="letter")
        self.assertEqual(fu.due_date, self.today)
        for bad in (("", "x"), ("mikhak_deficiency", " ")):
            with self.assertRaises(ValidationError):
                ops.add_letter(self.resp, self.pk, bad[0], None, bad[1])

    def test_manual_followup_done_and_reopen_and_visibility(self):
        fu = ops.add_followup(self.resp, self.pk, "تماس با مشتری", self.today.isoformat())
        with self.assertRaises(ValidationError):
            ops.add_followup(self.resp, self.pk, " ", self.today.isoformat())
        with self.assertRaises(ValidationError):
            ops.add_followup(self.resp, self.pk, "x", "نامعتبر")
        # همکار محول‌نشده چیزی نمی‌بیند و نمی‌تواند عمل کند
        self.assertEqual(ops.followups_for(self.col).count(), 0)
        with self.assertRaises(PermissionDenied):
            ops.set_followup_done(self.col, self.pk, fu.pk, True)
        cases.assign_case(self.resp, self.case, self.col)
        self.assertEqual(ops.followups_for(self.col).count(), 1)
        ops.set_followup_done(self.col, self.pk, fu.pk, True)
        self.assertEqual(ops.followups_for(self.resp).count(), 0)
        ops.set_followup_done(self.resp, self.pk, fu.pk, False)
        self.assertEqual(ops.followups_for(self.resp).count(), 1)

    def test_overdue_count_and_other_office_isolation(self):
        ops.add_followup(self.resp, self.pk, "قدیمی", (self.today - datetime.timedelta(days=2)).isoformat())
        ops.add_followup(self.resp, self.pk, "فردا", (self.today + datetime.timedelta(days=1)).isoformat())
        self.assertEqual(ops.overdue_count(self.resp), 1)
        other = f.responsible(f.office())
        self.assertEqual(ops.overdue_count(other), 0)
        with self.assertRaises(PermissionDenied):
            ops.add_followup(other, self.pk, "x", self.today.isoformat())

    def test_assignee_must_belong_to_the_office(self):
        outsider = f.responsible(f.office())
        with self.assertRaises(ValidationError):
            ops.add_followup(self.resp, self.pk, "x", self.today.isoformat(), outsider.pk)


class WarningsAndPagesTests(Base):
    def test_warnings_depend_on_the_stage_and_are_only_warnings(self):
        w = ops.warnings(self.case)
        self.assertTrue(any("مدرک اجباری" in x for x in w))
        self.assertFalse(any("رهگیری" in x for x in w))  # قبل از ثبت، نبود کد رهگیری خطا نیست
        self.advance("ready_mikhak")
        self.case.refresh_from_db()
        self.assertTrue(any("پرداختی" in x for x in ops.warnings(self.case)))
        self.receipt()
        ops.record_shipment(self.resp, self.pk, "initial", "1Z", speed="normal")
        cases.approve_status_change(self.resp, self.case, "sent")  # هشدار مانع نمی‌شود
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, "sent")

    def test_pages_and_posts_over_http(self):
        self.client.force_login(self.resp.user)
        url = reverse("case_detail", args=[self.pk])
        self.assertContains(self.client.get(url), "ثبت میخک، ارسال و پیگیری")
        self.client.post(reverse("fulfilment_receipt_save", args=[self.pk]),
                         {"tracking_code": "TRK-7", "receipt": SimpleUploadedFile("r.jpg", jpeg(passport_image()))})
        page = self.client.get(url)
        self.assertContains(page, "TRK-7")
        self.assertEqual(self.client.get(reverse("fulfilment_receipt_file", args=[self.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("followups")), "ارسال بسته به واشنگتن")
        self.assertContains(self.client.get(reverse("today")), "پیگیری‌های امروز")
        # همکار محول‌نشده فایل رسید را نمی‌بیند
        self.client.force_login(self.col.user)
        self.assertEqual(self.client.get(reverse("fulfilment_receipt_file", args=[self.pk])).status_code, 404)
        # ارسال مستقیم POST بدون مجوز چیزی عوض نمی‌کند
        self.client.post(reverse("fulfilment_shipment_add", args=[self.pk]), {"kind": "initial", "speed": "normal"})
        self.assertFalse(Shipment.objects.exists())


class PrintTests(Base):
    def test_every_print_page_renders_and_label_never_invents_an_address(self):
        self.client.force_login(self.resp.user)
        for kind in ("receipt", "checklist", "shipping", "label"):
            r = self.client.get(reverse("print_page", args=[self.pk, kind]))
            self.assertEqual(r.status_code, 200, kind)
        label = self.client.get(reverse("print_page", args=[self.pk, "label"]))
        self.assertContains(label, "نشانی فرستنده در تنظیمات دفتر وارد نشده است")
        self.assertContains(label, "نشانی گیرنده در تنظیمات دفتر وارد نشده است")
        self.assertEqual(self.client.get(reverse("print_page", args=[self.pk, "nope"])).status_code, 404)

    def test_label_uses_the_addresses_the_office_entered_and_the_customer_form_address(self):
        self.client.force_login(self.resp.user)
        self.client.post(reverse("settings"), {"action": "office_addresses", "ship_from_address": "OFFICE LINE 1\nTORONTO ON",
                                               "ship_to_address": "RECIPIENT LINE 1\nCITY ST 00000"})
        page = self.client.get(reverse("print_page", args=[self.pk, "label"]))
        self.assertContains(page, "OFFICE LINE 1")
        self.assertContains(page, "RECIPIENT LINE 1")
        from dastyar.passport_renewal.models import Form001Draft
        Form001Draft.objects.update_or_create(case=self.case, defaults={"address": "123 EXAMPLE AVE", "city": "TORONTO", "province": "ON", "postal": "M5V 2T6"})
        mine = self.client.get(reverse("print_page", args=[self.pk, "label"]) + "?to=customer")
        self.assertContains(mine, "123 EXAMPLE AVE")
        self.assertContains(mine, "M5V 2T6")

    def test_office_addresses_are_editable_only_by_non_colleagues(self):
        self.client.force_login(self.col.user)
        r = self.client.post(reverse("settings"), {"action": "office_addresses", "ship_from_address": "X"})
        self.assertEqual(r.status_code, 403)
        self.office.refresh_from_db()
        self.assertEqual(self.office.ship_from_address, "")

    def test_receipt_is_finance_only_and_other_office_gets_404(self):
        cases.assign_case(self.resp, self.case, self.col)
        self.client.force_login(self.col.user)
        self.assertEqual(self.client.get(reverse("print_page", args=[self.pk, "receipt"])).status_code, 403)
        self.assertEqual(self.client.get(reverse("print_page", args=[self.pk, "checklist"])).status_code, 200)
        other = f.responsible(f.office())
        self.client.force_login(other.user)
        self.assertEqual(self.client.get(reverse("print_page", args=[self.pk, "shipping"])).status_code, 404)

    def test_document_print_waits_for_all_images_before_enabling_the_button(self):
        from dastyar.documents import operations as docs
        att = docs.upload_document(self.resp, self.case.documents.get(item__code="passport_bio_page"),
                                   SimpleUploadedFile("p.jpg", jpeg(passport_image())))
        self.client.force_login(self.resp.user)
        page = self.client.get(reverse("print_page", args=[self.pk, "documents"]) + f"?attachment={att.pk}")
        self.assertContains(page, 'id="print-btn" disabled')
        self.assertContains(page, "data-print-img")
        self.assertEqual(self.client.get(reverse("print_page", args=[self.pk, "documents"]) + "?attachment=x").status_code, 404)


class FormVersionGuardTests(Base):
    """جواب CTO دور ۱۵ مورد ۱۹: نسخه تأییدشده فرم ۰۰۱ شرط عبور از «آماده فرم ۰۰۱» است، نه پیش‌نویس."""

    def test_leaving_ready_form_001_needs_a_confirmed_version_not_just_a_draft(self):
        from dastyar.passport_renewal.models import Form001Draft

        for code in ("awaiting_documents", "documents_complete", "ready_form_001"):
            cases.approve_status_change(self.resp, self.case, code)
            self.case.refresh_from_db()
        Form001Draft.objects.update_or_create(case=self.case, defaults={"first_en": "ANNA"})
        with self.assertRaises(ValidationError) as e:
            cases.approve_status_change(self.resp, self.case, "ready_mikhak")
        self.assertIn("نسخه تأییدشده", str(e.exception))
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, "ready_form_001")  # پیش‌نویس وضعیت را عوض نکرد
        f.confirmed_form_version(self.resp, self.case)
        cases.approve_status_change(self.resp, self.case, "ready_mikhak")

    def test_tracking_code_and_case_number_are_shown_with_persian_digits(self):
        self.receipt("TRK-12345")
        self.client.force_login(self.resp.user)
        page = self.client.get(reverse("case_detail", args=[self.pk]))
        self.assertContains(page, "TRK-۱۲۳۴۵")
        self.assertNotContains(page, "<bdi>TRK-12345")  # فقط مقدار فیلد ویرایش لاتین است
        sheet = self.client.get(reverse("print_page", args=[self.pk, "shipping"]))
        self.assertContains(sheet, "TRK-۱۲۳۴۵")


class UpsNumberLatinTests(Base):
    """جواب CTO دور ۱۶: شماره رهگیری UPS همیشه لاتین می‌ماند؛ کد رهگیری میخک (فقط رقم) فارسی نمایش داده می‌شود."""

    def test_ups_number_is_stored_and_shown_in_latin(self):
        self.receipt("12345")
        ops.record_shipment(self.resp, self.pk, "initial", " 1z ۹۹۹ab٣ ", speed="normal")
        self.assertEqual(Shipment.objects.get().tracking_number, "1Z999AB3")
        self.client.force_login(self.resp.user)
        page = self.client.get(reverse("case_detail", args=[self.pk]))
        self.assertContains(page, "<bdi>1Z999AB3</bdi>")
        self.assertContains(page, "<bdi>۱۲۳۴۵</bdi>")  # کد میخک فارسی
        sheet = self.client.get(reverse("print_page", args=[self.pk, "shipping"]))
        self.assertContains(sheet, "1Z999AB3")
