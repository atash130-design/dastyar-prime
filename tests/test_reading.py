"""
خواندن محلی MRZ گذرنامه: سمت سرور (docs/cto-answers-9.md و ۱۳).
مرورگر فقط دو ردیف متن خام می‌فرستد؛ سرور خودش اعتبارسنجی می‌کند. هیچ مدرک واقعی در کار نیست (نمونه ICAO).
"""

import json
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import mrz
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentReading
from dastyar.passport_renewal import form001, form001_ops as ops
from dastyar.passport_renewal.models import Form001Draft

from . import factories as f
from .test_info_block import jpeg, passport_image

L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"


def line1(surname, given):
    body = f"P<UTO{surname}<<{given.replace(' ', '<')}"
    return body.ljust(44, "<")


def line2(number="AB1234567", dob="850301", sex="M", expiry="300101", personal=""):
    n, p = number.ljust(9, "<"), personal.ljust(14, "<")
    body = n + mrz.check_digit(n) + "UTO" + dob + mrz.check_digit(dob) + sex + expiry + mrz.check_digit(expiry) \
        + p + mrz.check_digit(p)
    return body + mrz.check_digit(body[0:10] + body[13:20] + body[21:43])


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-reading-")
        # این آزمون‌ها متن فرستاده‌شده از مرورگر را می‌سنجند؛ خواندن روی سرور در tests/test_passport_server_ocr.py
        o = override_settings(PRIVATE_MEDIA_ROOT=media, PASSPORT_SERVER_OCR=False)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.customer.first_name_en = self.customer.last_name_en = ""  # نام انگلیسی هنوز وارد نشده
        self.customer.latin_name_source = ""
        self.customer.save()
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.att = docs.upload_document(
            self.resp, self.case.documents.get(item__code="passport_bio_page"),
            SimpleUploadedFile("p.jpg", jpeg(passport_image())),
        )
        self.url = reverse("form001_reading", args=[self.case.pk, self.att.pk])

    def post(self, body, user=None, url=None):
        self.client.force_login((user or self.resp).user)
        return self.client.post(url or self.url, json.dumps(body), content_type="application/json")

    def read_ok(self, l1=L1, l2=L2, **meta):
        r = self.post({"line1": l1, "line2": l2, **meta})
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def suggestions(self):
        return form001.suggest(self.case, {})


class EndpointTests(Base):
    def test_valid_reading_is_validated_by_the_server_and_saved_with_measurements(self):
        j = self.read_ok(method="ocr", confidence=87.5, attempts=2, load_ms=4100, recognize_ms=2300, total_ms=6700,
                         client_info="Chromium test")
        self.assertTrue(j["valid"] and j["saved"])
        self.assertEqual(j["errors"], [])
        reading = DocumentReading.objects.get()
        self.assertTrue(reading.valid)
        self.assertEqual((reading.attempts, reading.load_ms, reading.recognize_ms, reading.total_ms), (2, 4100, 2300, 6700))
        self.assertEqual((reading.confidence, reading.method, reading.client_info), (87.5, "ocr", "Chromium test"))
        self.assertEqual(reading.created_by, self.resp.user)
        self.assertEqual(reading.data["surname"], "ERIKSSON")

    def test_action_log_records_the_event_but_never_the_mrz_text(self):
        self.read_ok(total_ms=1234)
        log = self.office.action_logs.get(action="documents.mrz_read")
        self.assertTrue(log.details["valid"])
        self.assertNotIn("ERIKSSON", json.dumps(log.details, ensure_ascii=False))
        self.assertNotIn("L898902C3", json.dumps(log.details))

    def test_dry_run_validates_without_saving(self):
        j = self.read_ok(dry_run=True)
        self.assertEqual((j["valid"], j["saved"]), (True, False))
        self.assertFalse(DocumentReading.objects.exists())

    def test_invalid_reading_is_saved_for_measurement_but_never_makes_suggestions(self):
        bad = L2[:9] + "5" + L2[10:]  # رقم کنترل شماره گذرنامه غلط
        j = self.read_ok(l2=bad)
        self.assertEqual((j["valid"], j["saved"]), (False, True))
        self.assertTrue(j["errors"])
        self.assertFalse(DocumentReading.objects.get().valid)
        self.assertEqual(self.suggestions(), {key: s for key, s in self.suggestions().items() if not s.get("from_reading")})
        self.assertNotIn("last_en", self.suggestions())

    def test_server_ignores_anything_the_browser_claims_about_the_result(self):
        bad = L2[:9] + "5" + L2[10:]
        self.read_ok(l2=bad, valid=True, surname="HACKER", given_names="EVIL", sex="M", personal_number="1111111111",
                     data={"valid": True})
        reading = DocumentReading.objects.get()
        self.assertFalse(reading.valid)
        self.assertEqual(reading.data["surname"], "ERIKSSON")
        self.assertNotIn("last_en", self.suggestions())

    def test_bad_requests(self):
        self.client.force_login(self.resp.user)
        self.assertEqual(self.client.post(self.url, "not json", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(self.url, "[1,2]", content_type="application/json").status_code, 400)
        self.assertEqual(self.post({"line1": "", "line2": ""}).status_code, 422)
        self.assertEqual(self.post({"line1": L1}).status_code, 422)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(DocumentReading.objects.exists())

    def test_hostile_numbers_are_bounded(self):
        self.read_ok(confidence=500, attempts=9999, load_ms=-5, recognize_ms="abc", total_ms=10 ** 12, client_info="x" * 999)
        r = DocumentReading.objects.get()
        self.assertIsNone(r.confidence)
        self.assertEqual(r.attempts, 50)
        self.assertEqual((r.load_ms, r.recognize_ms, r.total_ms), (None, None, None))
        self.assertEqual(len(r.client_info), 200)

    def test_access_rules(self):
        self.assertEqual(self.client.post(self.url, "{}", content_type="application/json").status_code, 302)
        outsider, col = f.responsible(f.office()), f.colleague(self.office)
        for who in (outsider, col):
            self.assertEqual(self.post({"line1": L1, "line2": L2}, user=who).status_code, 404, who.role)
        self.assertFalse(DocumentReading.objects.exists())
        cases.assign_case(self.resp, self.case, col)
        self.assertEqual(self.post({"line1": L1, "line2": L2}, user=col).status_code, 200)

    def test_only_the_passport_page_and_only_while_active(self):
        birth = docs.upload_document(self.resp, self.case.documents.get(item__code="birth_certificate"),
                                     SimpleUploadedFile("b.jpg", jpeg(passport_image())))
        url = reverse("form001_reading", args=[self.case.pk, birth.pk])
        self.assertEqual(self.post({"line1": L1, "line2": L2}, url=url).status_code, 404)
        docs.set_aside(self.resp, self.att)
        self.assertEqual(self.post({"line1": L1, "line2": L2}).status_code, 404)


class SuggestionsFromAValidReadingTests(Base):
    def test_latin_names_gender_come_only_from_the_mrz_and_are_only_suggestions(self):
        self.read_ok()
        s = self.suggestions()
        self.assertEqual((s["last_en"]["value"], s["first_en"]["value"]), ("ERIKSSON", "ANNA MARIA"))
        self.assertEqual(s["gender"]["value"], "زن")
        for key in ("first_en", "last_en", "gender"):
            self.assertTrue(s[key]["from_reading"], key)
            self.assertEqual(s[key]["source"], "خواندن گذرنامه")  # بدون واژه‌های فنی (MRZ / رقم کنترل)
        # هیچ‌چیز ذخیره نشده است
        self.assertFalse(Form001Draft.objects.filter(case=self.case).exclude(first_en="").exists())
        self.assertEqual(ops.data_of(ops.get_draft(self.resp, self.case))["first_en"], "")

    def test_works_even_when_the_customer_has_no_passport_source_for_latin_names(self):
        self.assertEqual(self.customer.latin_name_source, "")
        self.read_ok()
        self.assertEqual(self.suggestions()["first_en"]["value"], "ANNA MARIA")

    def test_birth_date_is_never_suggested_from_the_gregorian_mrz_date(self):
        self.read_ok()
        s = self.suggestions()
        self.assertNotIn("birth_date", s)  # بند ۳۹: تاریخ میلادی بدون بررسی شمسی وارد نمی‌شود
        self.assertNotIn("last_exit_date", s)
        self.assertEqual(DocumentReading.objects.get().data["birth_date"], "1974-08-12")  # فقط مرجع

    def test_national_id_only_when_the_personal_number_is_a_valid_national_id(self):
        nid = f.national_id(246813579)
        self.read_ok(l1=line1("RAD", "ALI"), l2=line2(personal=nid))
        self.assertEqual(self.suggestions()["national_id"]["value"], nid)
        DocumentReading.objects.all().delete()
        wrong = nid[:9] + str((int(nid[9]) + 1) % 10)
        self.read_ok(l1=line1("RAD", "ALI"), l2=line2(personal=wrong))
        self.assertNotIn("national_id", self.suggestions())  # رقم کنترل کد ملی غلط
        DocumentReading.objects.all().delete()
        self.read_ok()  # شماره شخصی ZE184226B ده‌رقمی نیست
        self.assertNotIn("national_id", self.suggestions())

    def test_a_different_customer_value_stays_primary_and_the_reading_is_offered_beside_it(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANA", "ERIKSON"
        self.customer.latin_name_source = "passport_entry"
        self.customer.save()
        self.read_ok()
        s = self.suggestions()
        self.assertEqual((s["first_en"]["value"], s["last_en"]["value"]), ("ANA", "ERIKSON"))  # واردشده توسط دفتر
        self.assertEqual(s["first_en"]["reading_alt"]["value"], "ANNA MARIA")  # خواندن، کنارش
        self.assertEqual(s["last_en"]["reading_alt"]["value"], "ERIKSSON")

    def test_equal_values_make_a_single_suggestion_without_an_alternative(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANNA MARIA", "ERIKSSON"
        self.customer.latin_name_source = "passport_entry"
        self.customer.save()
        self.read_ok()
        self.assertNotIn("reading_alt", self.suggestions()["first_en"])

    def test_accepting_the_reading_replaces_the_value_and_needs_separate_confirmation(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANA", "ERIKSON"
        self.customer.latin_name_source = "passport_entry"
        self.customer.save()
        self.read_ok()
        draft = ops.accept_reading_values(self.resp, self.case, ["last_en", "first_en"])
        self.assertEqual((draft.first_en, draft.last_en), ("ANNA MARIA", "ERIKSSON"))
        self.assertTrue({"first_en", "last_en"} <= set(draft.needs_review))
        with self.assertRaises(Exception):  # مدیر نمی‌تواند تأیید کند
            ops.confirm_review(f.manager(self.office), self.case, "first_en")
        ops.confirm_review(self.resp, self.case, "first_en")
        # فقط کلیدهایی که خوانده شده‌اند اعمال می‌شوند
        draft = ops.accept_reading_values(self.resp, self.case, ["father_en", "city"])
        self.assertEqual(draft.father_en, "")

    def test_existing_draft_value_that_differs_is_a_conflict_never_overwritten(self):
        ops.save_draft(self.resp, self.case, {"first_en": "ANA"})
        self.read_ok()
        s = form001.suggest(self.case, ops.data_of(self.case.form001))
        self.assertTrue(s["first_en"]["conflict"])
        self.assertEqual(s["first_en"]["value"], "ANNA MARIA")
        self.assertEqual(ops.data_of(Form001Draft.objects.get(case=self.case))["first_en"], "ANA")

    def test_no_names_means_no_latin_suggestion_never_built_from_persian(self):
        self.read_ok(l1="P<UTO" + "<" * 39, l2=L2)  # ردیف اول بدون نام
        s = self.suggestions()
        self.assertNotIn("first_en", s)
        self.assertNotIn("last_en", s)
        self.assertFalse(DocumentReading.objects.get().valid)

    def test_a_set_aside_passport_no_longer_suggests_anything(self):
        self.read_ok()
        docs.set_aside(self.resp, self.att)
        self.assertNotIn("first_en", self.suggestions())
        docs.restore(self.resp, self.att)
        self.assertIn("first_en", self.suggestions())

    def test_latest_valid_reading_wins_and_invalid_ones_do_not_replace_it(self):
        self.read_ok(l1=line1("FIRST", "ONE"), l2=line2())
        self.read_ok(l1=line1("SECOND", "TWO"), l2=line2(number="ZZ9999999", dob="900101"))
        self.assertEqual(self.suggestions()["last_en"]["value"], "SECOND")
        good = line2()
        broken = good[:9] + str((int(good[9]) + 1) % 10) + good[10:]  # رقم کنترل همیشه واقعاً عوض می‌شود
        self.assertNotEqual(broken, good)
        self.read_ok(l1=line1("BROKEN", "THREE"), l2=broken)  # نامعتبر
        self.assertEqual(self.suggestions()["last_en"]["value"], "SECOND")

    def test_form_page_shows_the_reading_as_an_unconfirmed_suggestion(self):
        self.read_ok()
        self.client.force_login(self.resp.user)
        r = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        html = r.content.decode()
        self.assertIn("ANNA MARIA", html)
        self.assertIn("خواندن گذرنامه", html)
        self.assertIn("suggested__first_en", html)  # پیش‌پُر و تأییدنشده
        self.assertEqual(Form001Draft.objects.get(case=self.case).first_en, "")


class LatinSourceLabelTests(Base):
    """D2 (docs/cto-answers-14.md): برچسب منبع پس از خواندن معتبر که نام را تأیید می‌کند."""

    def test_valid_reading_matching_the_entered_name_records_the_reading_source(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANNA MARIA", "ERIKSSON"
        self.customer.latin_name_source = self.customer.LATIN_FROM_PASSPORT_ENTRY
        self.customer.save()
        self.read_ok()
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.latin_name_source, self.customer.LATIN_FROM_PASSPORT_READING)

    def test_different_name_is_never_replaced_and_source_stays(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANNA", "SMITH"
        self.customer.latin_name_source = self.customer.LATIN_FROM_PASSPORT_ENTRY
        self.customer.save()
        self.read_ok()
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.last_name_en, self.customer.latin_name_source),
                         ("SMITH", self.customer.LATIN_FROM_PASSPORT_ENTRY))

    def test_dry_run_and_invalid_reading_do_not_change_the_source(self):
        self.customer.first_name_en, self.customer.last_name_en = "ANNA MARIA", "ERIKSSON"
        self.customer.latin_name_source = self.customer.LATIN_FROM_PASSPORT_ENTRY
        self.customer.save()
        self.post({"line1": L1, "line2": L2, "dry_run": True})
        self.post({"line1": L1, "line2": L2[:-1] + "9"})
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.latin_name_source, self.customer.LATIN_FROM_PASSPORT_ENTRY)


# متن چاپی ساختگی صفحه مشخصات (نام و شماره‌ها خیالی)
FA_TEXT = "نام پدر: رضا\nمحل تولد: تهران\nتاریخ تولد: ۱۳۵۳/۰۵/۲۱\nشماره شناسنامه: ۴۸۲۱\nکد ملی: ۰۰۱۲۳۴۵۶۷۹"
EN_TEXT = "FATHER'S NAME REZA\nPLACE OF BIRTH TEHRAN"


class PrintedPageSuggestionTests(Base):
    def test_printed_values_become_suggestions_only_when_two_persian_reads_agree(self):
        self.read_ok(viz_latin=EN_TEXT, viz_persian=[FA_TEXT, FA_TEXT])
        s = self.suggestions()
        expected = {"father": "رضا", "father_en": "REZA", "birth_place": "تهران", "birth_number": "4821",
                    "national_id": "0012345679", "birth_date": "1353/05/21"}
        for key, value in expected.items():
            self.assertIn(key, s, key)
        reading = DocumentReading.objects.get()
        self.assertEqual({k: reading.data["viz"].get(k) for k in expected}, expected)
        self.assertNotIn("viz_latin", json.dumps(reading.data, ensure_ascii=False))  # متن خام ذخیره نمی‌شود
        self.assertNotIn("نام پدر", json.dumps(reading.data, ensure_ascii=False))
        # هیچ‌چیز بدون تأیید ذخیره نشده
        data = ops.data_of(ops.get_draft(self.resp, self.case))
        for key in expected:
            self.assertFalse(data.get(key), key)

    def test_disagreeing_or_single_persian_reads_leave_fields_empty(self):
        other = FA_TEXT.replace("رضا", "رضی").replace("۴۸۲۱", "۴۸۲۷")
        self.read_ok(viz_latin="", viz_persian=[FA_TEXT, other])
        viz = DocumentReading.objects.get().data["viz"]
        self.assertNotIn("father", viz)
        self.assertNotIn("birth_number", viz)
        self.assertEqual(viz["national_id"], "0012345679")  # هر دو یکسان و رقم کنترل درست

    def test_one_read_alone_is_never_enough_except_for_a_birth_date_confirmed_by_the_passport(self):
        self.read_ok(viz_persian=[FA_TEXT])
        self.assertEqual(DocumentReading.objects.get().data["viz"], {"birth_date": "1353/05/21"})

    def test_birth_date_not_matching_the_checked_passport_date_is_dropped(self):
        wrong = FA_TEXT.replace("۱۳۵۳/۰۵/۲۱", "۱۳۵۳/۰۵/۲۷")
        self.read_ok(viz_persian=[wrong, wrong])
        self.assertNotIn("birth_date", DocumentReading.objects.get().data["viz"])

    def test_bad_national_id_checksum_is_dropped(self):
        bad = FA_TEXT.replace("۰۰۱۲۳۴۵۶۷۹", "۰۰۱۲۳۴۵۶۷۸")
        self.read_ok(viz_persian=[bad, bad])
        self.assertNotIn("national_id", DocumentReading.objects.get().data["viz"])

    def test_invalid_mrz_reading_ignores_printed_text(self):
        r = self.post({"line1": L1, "line2": L2[:-1] + "9", "viz_persian": [FA_TEXT, FA_TEXT]})
        if r.status_code == 200 and DocumentReading.objects.exists():
            self.assertNotIn("viz", DocumentReading.objects.get().data)


class IssuePlaceFromPrintedBirthPlaceTests(Base):
    def test_issue_place_is_only_an_editable_suggestion_from_the_read_birth_place(self):
        self.read_ok(viz_persian=[FA_TEXT, FA_TEXT])
        s = self.suggestions()
        self.assertEqual(s["issue_place"]["value"], "تهران")
        self.assertTrue(s["issue_place"]["needs_review"])
        self.assertFalse(ops.data_of(ops.get_draft(self.resp, self.case)).get("issue_place"))
