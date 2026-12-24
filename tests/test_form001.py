"""
آزمون‌های قدم ۴ — فرم ۰۰۱: A10 (اعتبارسنجی) و A11 (اصلاح و نسخه‌بندی فرم).
همه داده‌ها ساختگی‌اند.
"""

import shutil
import tempfile

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.officialforms.models import FormVersion
from dastyar.passport_renewal import borders, form001
from dastyar.passport_renewal import form001_ops as ops

from . import factories as f

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def complete_answers(**overrides):
    data = {
        "first_name": "نام‌آزمایشی", "last_name": "خانوادگی‌آزمایشی",
        "first_en": "testname", "last_en": "testsurname",
        "father": "پدرآزمایشی", "father_en": "testfather",
        "national_id": f.national_id(123123123), "birth_number": "1234",
        "birth_date": "۱۳۶۵/۴/۲۱", "birth_place": "تهران", "issue_place": "تهران",
        "gender": "زن",
        "address": "100 Example Street", "unit": "", "city": "Toronto", "province": "ON",
        "postal": "m5v 1a1", "phone": "416-555-0100", "home_phone": "", "email": "Test@Example.com",
        "residence_type": "ویزای کار", "foreign_citizen": "خیر", "asylum": "خیر",
        "education": "لیسانس", "last_exit_date": "1400/01/15",
        "last_exit_border": borders.DEFAULT, "form_date": "1405/09/08",
    }
    data.update(overrides)
    return data


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-f1-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office), f.passport_service())

    def fill(self, **overrides):
        draft, errors = ops.save_draft(self.resp, self.case, complete_answers(**overrides))
        return draft, errors

    def st(self):
        return ops.status(self.case, ops.get_draft(self.resp, self.case))


class A10ValidationTests(Base):
    def test_complete_answers_are_valid_and_normalized(self):
        draft, errors = self.fill()
        self.assertEqual(errors, {})
        self.assertEqual(draft.birth_date, "1365/04/21")
        self.assertEqual((draft.first_en, draft.last_en), ("TESTNAME", "TESTSURNAME"))
        self.assertEqual(draft.postal, "M5V 1A1")
        self.assertTrue(self.st()["ready"])

    def test_national_id_check_digit(self):
        valid = f.national_id(123123123)
        _, errors = self.fill(national_id=valid[:9] + str((int(valid[9]) + 1) % 10))
        self.assertIn("national_id", errors)

    def test_gregorian_date_rejected_not_converted(self):
        _, errors = self.fill(birth_date="1986/07/12")
        self.assertIn("میلادی", errors["birth_date"])
        draft = ops.get_draft(self.resp, self.case)
        self.assertEqual(draft.birth_date, "1986/07/12")  # بدون تبدیل خودکار

    def test_invalid_shamsi_dates(self):
        for bad in ("1365/07/31", "1404/12/30", "1365/13/01", "65/4/21", "abc"):
            _, errors = self.fill(birth_date=bad)
            self.assertIn("birth_date", errors, bad)
        _, errors = self.fill(birth_date="1403/12/30")  # سال کبیسه
        self.assertNotIn("birth_date", errors)

    def test_exit_before_birth_and_future_dates(self):
        _, errors = self.fill(birth_date="1370/01/01", last_exit_date="1369/01/01")
        self.assertIn("last_exit_date", errors)
        _, errors = self.fill(last_exit_date="1499/01/01")
        self.assertIn("آینده", errors["last_exit_date"])

    def test_po_box_rejected(self):
        _, errors = self.fill(address="P.O. Box 123")
        self.assertIn("صندوق پستی", errors["address"])

    def test_postal_code_correction_suggested_not_applied(self):
        draft, errors = self.fill(postal="M5V IAI")
        self.assertIn("M5V 1A1", errors["postal"])  # کد پستی بخشی از نشانی است: لاتین
        self.assertEqual(draft.postal, "M5V IAI")
        _, errors = self.fill(postal="90210")
        self.assertNotIn("postal", errors)

    def test_latin_names_only_english_letters(self):
        _, errors = self.fill(first_en="علی")
        self.assertIn("first_en", errors)

    def test_bad_choice_and_border(self):
        _, errors = self.fill(gender="other", last_exit_border="مرز ناموجود")
        self.assertIn("gender", errors)
        self.assertIn("last_exit_border", errors)

    def test_borders_list_has_59_and_other(self):
        self.assertEqual(len(borders.ALL), 59)
        self.fill(last_exit_border=borders.OTHER, last_exit_border_other="مرز دستی")
        self.assertNotIn("last_exit_border_other", self.st()["missing"])


class ConditionalFieldTests(Base):
    def test_military_only_for_men(self):
        self.fill(gender="زن")
        self.assertNotIn("military", self.st()["missing"])
        self.fill(gender="مرد")
        self.assertIn("military", self.st()["missing"])

    def test_residence_conditions(self):
        self.fill(residence_type="غیره")
        self.assertIn("residence_other", self.st()["missing"])
        self.fill(residence_type="تابعیت")
        st = self.st()
        self.assertIn("residence_basis", st["missing"])
        self.assertNotIn("residence_other", st["missing"])
        self.assertIsNotNone(st["image_problem"])

    def test_asylum_reason_only_when_yes(self):
        self.fill(asylum="بله")
        self.assertIn("asylum_reason", self.st()["missing"])

    def test_hidden_values_kept_but_not_in_version(self):
        self.fill(gender="مرد", military="مشمول غایب")
        self.fill(gender="زن")
        draft = ops.get_draft(self.resp, self.case)
        self.assertEqual(draft.military, "مشمول غایب")  # اطلاعات پاک نشد
        version = ops.approve_version(self.resp, self.case)
        self.assertNotIn("military", version.data)

    def test_no_tick_is_guessed(self):
        suggestions = form001.suggest(self.case, {})
        for key in ("foreign_citizen", "asylum", "gender", "residence_type", "education", "military"):
            self.assertNotIn(key, suggestions)


class SuggestionTests(Base):
    def test_suggestions_only_for_empty_fields(self):
        sug = ops.suggestions(self.resp, self.case)
        self.assertEqual(sug["last_name"]["value"], "خانوادگی‌آزمایشی")
        self.assertFalse(sug["last_name"]["conflict"])
        ops.save_draft(self.resp, self.case, {"last_name": "مقدار دستی"})
        sug = ops.suggestions(self.resp, self.case)
        self.assertTrue(sug["last_name"]["conflict"])
        # پذیرش همه پیشنهادهای بدون اختلاف، پاسخ موجود را عوض نمی‌کند
        keys = [k for k, s in sug.items() if not s["conflict"]]
        draft = ops.accept_suggestions(self.resp, self.case, keys)
        self.assertEqual(draft.last_name, "مقدار دستی")

    def test_issue_place_and_border_need_separate_approval(self):
        ops.save_draft(self.resp, self.case, {"birth_place": "شیراز"})
        draft = ops.accept_suggestions(self.resp, self.case, ["issue_place", "last_exit_border", "form_date"])
        self.assertEqual(draft.issue_place, "شیراز")
        self.assertEqual(draft.last_exit_border, borders.DEFAULT)
        self.assertEqual(set(draft.needs_review), {"issue_place", "last_exit_border"})
        self.fill()  # پرکردن بقیه؛ issue_place و مرز با همان مقدار دستی بازنویسی می‌شوند
        ops.save_draft(self.resp, self.case, {})
        mgr = f.manager(self.office)
        with self.assertRaises(PermissionDenied):
            ops.confirm_review(mgr, self.case, "issue_place")

    def test_review_flag_blocks_approval_until_confirmed(self):
        self.fill(issue_place="", last_exit_border="")
        ops.accept_suggestions(self.resp, self.case, ["issue_place", "last_exit_border"])
        self.assertFalse(self.st()["ready"])
        with self.assertRaises(ValidationError):
            ops.approve_version(self.resp, self.case)
        ops.confirm_review(self.resp, self.case, "issue_place")
        ops.confirm_review(self.resp, self.case, "last_exit_border")
        self.assertTrue(self.st()["ready"])


class A11VersioningTests(Base):
    def test_single_field_correction_keeps_others(self):
        self.fill()
        before = ops.data_of(ops.get_draft(self.resp, self.case))
        ops.save_draft(self.resp, self.case, {"city": "Ottawa"})
        after = ops.data_of(ops.get_draft(self.resp, self.case))
        changed = {k for k in before if before[k] != after[k]}
        self.assertEqual(changed, {"city"})

    def test_confirmed_blank_saves_but_is_not_complete(self):
        self.fill(father="")
        self.assertFalse(self.st()["ready"])
        mgr = f.manager(self.office)
        with self.assertRaises(PermissionDenied):
            ops.set_confirmed_blank(mgr, self.case, "father", True)
        ops.set_confirmed_blank(self.resp, self.case, "father", True)
        st = self.st()
        self.assertTrue(st["ready"])
        self.assertFalse(st["complete"])
        version = ops.approve_version(self.resp, self.case)
        self.assertEqual(version.confirmed_blank, ["father"])
        # پر کردن فیلد، تأیید خالی‌ماندن را برمی‌دارد
        draft, _ = ops.save_draft(self.resp, self.case, {"father": "پدر"})
        self.assertNotIn("father", draft.confirmed_blank)

    def test_versions_are_kept_and_immutable(self):
        self.fill()
        v1 = ops.approve_version(self.resp, self.case)
        ops.save_draft(self.resp, self.case, {"city": "Ottawa"})
        v2 = ops.approve_version(self.resp, self.case)
        self.assertEqual((v1.number, v2.number), (1, 2))
        v1.refresh_from_db()
        self.assertEqual(v1.data["city"], "Toronto")
        self.assertEqual(v2.data["city"], "Ottawa")
        self.assertEqual(v1.saved_by, self.resp.user)
        with self.assertRaises(ValueError):
            v1.save()
        self.assertEqual(self.case.office.action_logs.filter(action="form001.version_saved").count(), 2)

    def test_only_office_responsible_approves_colleague_edits_assigned(self):
        self.fill()
        col = f.colleague(self.office)
        with self.assertRaises(PermissionDenied):
            ops.save_draft(col, self.case, {"city": "X"})
        cases.assign_case(self.resp, self.case, col)
        ops.save_draft(col, self.case, {"city": "Hamilton"})
        for m in (col, f.manager(self.office)):
            with self.assertRaises(PermissionDenied):
                ops.approve_version(m, self.case)

    def test_other_office_cannot_read_or_write(self):
        outsider = f.responsible(f.office())
        with self.assertRaises(PermissionDenied):
            ops.get_draft(outsider, self.case)
        with self.assertRaises(PermissionDenied):
            ops.save_draft(outsider, self.case, {"city": "X"})

    def test_saving_form_does_not_change_case_status(self):
        self.fill()
        ops.approve_version(self.resp, self.case)
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, "new")


class ResidenceImageTests(Base):
    def test_permanent_residence_needs_image_or_explicit_omission(self):
        self.fill(residence_type="کارت اقامت دائم", residence_basis="اشتغال")
        self.assertFalse(self.st()["ready"])
        doc = self.case.documents.get(item__code="residence")
        a = docs.upload_document(self.resp, doc, SimpleUploadedFile("pr.jpg", JPEG))
        ops.set_residence_image(self.resp, self.case, a)
        self.assertTrue(self.st()["ready"])
        docs.set_aside(self.resp, a)
        self.assertIsNotNone(self.st()["image_problem"])
        ops.set_residence_image(self.resp, self.case, None, omitted=True)
        self.assertTrue(self.st()["ready"])

    def test_image_must_be_this_cases_residence_document(self):
        other_doc = self.case.documents.get(item__code="photo_2x2")
        a = docs.upload_document(self.resp, other_doc, SimpleUploadedFile("p.jpg", JPEG))
        with self.assertRaises(PermissionDenied):
            ops.set_residence_image(self.resp, self.case, a)

    def test_only_office_responsible_confirms_empty_frame(self):
        with self.assertRaises(PermissionDenied):
            ops.set_residence_image(f.manager(self.office), self.case, None, omitted=True)


class Form001UiTests(Base):
    def test_profile_tab_and_actions_over_http(self):
        self.client.force_login(self.resp.user)
        url = reverse("case_detail", args=[self.case.pk]) + "?tab=profile"
        r = self.client.get(url)
        self.assertContains(r, "پرسشنامه فرم ۰۰۱")
        self.assertContains(r, "تأیید همه پیشنهادها")
        self.assertContains(r, "فرودگاه بین‌المللی امام خمینی")
        self.client.post(reverse("form001_save", args=[self.case.pk]), complete_answers())
        self.client.post(reverse("form001_approve", args=[self.case.pk]))
        self.assertEqual(FormVersion.objects.filter(case=self.case).count(), 1)
        r = self.client.get(url)
        self.assertContains(r, "نسخه ۱")
        self.assertContains(self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=history"),
                            "تأیید و ذخیره نسخه فرم ۰۰۱")

    def test_colleague_sees_no_approve_button_and_direct_post_fails(self):
        col = f.colleague(self.office)
        cases.assign_case(self.resp, self.case, col)
        ops.save_draft(self.resp, self.case, complete_answers())
        self.client.force_login(col.user)
        r = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        self.assertNotContains(r, "تأیید و ذخیره نسخه جدید")
        self.client.post(reverse("form001_approve", args=[self.case.pk]))
        self.assertFalse(FormVersion.objects.exists())

    def test_other_office_gets_404(self):
        outsider = f.responsible(f.office())
        self.client.force_login(outsider.user)
        r = self.client.post(reverse("form001_save", args=[self.case.pk]), {"city": "X"})
        self.assertEqual(r.status_code, 404)


class OfficeReportDec24Tests(Base):
    """گزارش دفتر ۲۴ دسامبر: برگشت به همان مدرک بعد از ذخیره، و آمدن خودکار تصویر مدرک اقامت در قاب."""

    def test_after_saving_the_page_stays_on_the_document_that_was_open(self):
        self.client.force_login(self.resp.user)
        page = reverse("case_detail", args=[self.case.pk]) + "?tab=profile&view=29&page=full"
        r = self.client.post(reverse("form001_save", args=[self.case.pk]), {"city": "Markham"},
                             HTTP_REFERER="http://testserver" + page)
        self.assertEqual(r.status_code, 302)
        self.assertIn("view=29", r["Location"])
        self.assertIn("page=full", r["Location"])
        self.assertTrue(r["Location"].endswith("#form001"))

    def test_referer_from_another_page_or_site_is_ignored(self):
        self.client.force_login(self.resp.user)
        for ref in ("http://evil.example" + reverse("case_detail", args=[self.case.pk]) + "?view=5",
                    "http://testserver/elsewhere/?view=5"):
            r = self.client.post(reverse("form001_save", args=[self.case.pk]), {"city": "Markham"}, HTTP_REFERER=ref)
            self.assertNotIn("view=", r["Location"])

    def test_edited_suggestion_is_saved_as_typed(self):
        # مقدار پیشنهادی اصلاح‌شده با «ذخیره اصلاح» (فرم اصلی) همان مقدار اصلاح‌شده ذخیره می‌شود
        self.client.force_login(self.resp.user)
        self.client.post(reverse("form001_save", args=[self.case.pk]),
                         {"address": "563 SAMPLE LANE", "suggested__address": "5 63 SAMPLE LANE OH"})
        self.assertEqual(ops.get_draft(self.resp, self.case).address, "563 SAMPLE LANE")

    def test_residence_document_goes_into_the_frame_automatically(self):
        doc = self.case.documents.get(item__code="residence")
        a = docs.upload_document(self.resp, doc, SimpleUploadedFile("pr.jpg", JPEG))
        draft = ops.get_draft(self.resp, self.case)
        self.assertEqual(ops.effective_residence_image(draft), (a, True))
        self.fill(residence_type="کارت اقامت دائم", residence_basis="اشتغال")
        self.assertTrue(self.st()["ready"])
        self.assertEqual(ops.snapshot(ops.get_draft(self.resp, self.case))["residence_image_attachment"], a.pk)

    def test_confirmed_empty_frame_is_not_filled_automatically(self):
        doc = self.case.documents.get(item__code="residence")
        docs.upload_document(self.resp, doc, SimpleUploadedFile("pr.jpg", JPEG))
        ops.set_residence_image(self.resp, self.case, None, omitted=True)
        self.assertEqual(ops.effective_residence_image(ops.get_draft(self.resp, self.case)), (None, False))
