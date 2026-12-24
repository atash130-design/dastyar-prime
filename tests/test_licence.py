"""
خواندن نشانی گواهینامه انتاریو (چک‌لیست ۲۵، ۲۶، ۷۰). همه متن‌ها و نشانی‌ها خیالی‌اند؛ هیچ مدرک واقعی در کار نیست.
"""

import datetime

from django.test import SimpleTestCase

from dastyar.documents import licence


def parse(*lines):
    return licence.parse_licence_text("\n".join(lines))


class AddressParsingTests(SimpleTestCase):
    def test_plain_address_city_province_postal(self):
        r = parse("DRIVER'S LICENCE", "A1234-56789-01234", "RAD,SAMPLE", "123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "DOB 1985/03/01")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit, r.city, r.province, r.postal),
                         ("123 EXAMPLE AVE", "", "TORONTO", "ON", "M5V 2T6"))
        self.assertEqual(r.birth_date, datetime.date(1985, 3, 1))

    def test_postal_code_on_its_own_line(self):
        r = parse("55 SAMPLE RD", "NORTH YORK ON", "M2N 1A1")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.city, r.postal), ("55 SAMPLE RD", "NORTH YORK", "M2N 1A1"))

    def test_unit_only_with_a_label_or_hash(self):
        for line, street, unit in (("123 EXAMPLE AVE UNIT 4", "123 EXAMPLE AVE", "4"),
                                   ("123 EXAMPLE AVE APT 12B", "123 EXAMPLE AVE", "12B"),
                                   ("123 EXAMPLE AVE SUITE 300", "123 EXAMPLE AVE", "300"),
                                   ("123 EXAMPLE AVE #7", "123 EXAMPLE AVE", "7"),
                                   ("# 7 123 EXAMPLE AVE", "123 EXAMPLE AVE", "7")):
            r = parse(line, "TORONTO ON M5V 2T6")
            self.assertTrue(r.valid, (line, r.errors))
            self.assertEqual((r.address, r.unit), (street, unit), line)

    def test_unit_on_its_own_line_above_or_below_street(self):
        r = parse("123 EXAMPLE AVE", "UNIT 4", "TORONTO ON M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit), ("123 EXAMPLE AVE", "4"))

    def test_unit_is_never_guessed_from_the_street_number(self):
        r = parse("4-123 EXAMPLE AVE", "TORONTO ON M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit), ("4-123 EXAMPLE AVE", ""))

    def test_ocr_confusions_in_postal_code_are_fixed_only_when_the_pattern_then_fits(self):
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6".replace("M5V 2T6", "M5V 2TG"))  # G در جایگاه رقم → 6
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.postal, "M5V 2T6")
        r = parse("123 EXAMPLE AVE", "TORONTO ON MSV 2T6")  # S در جایگاه رقم → 5
        self.assertEqual(r.postal, "M5V 2T6")
        r = parse("123 EXAMPLE AVE", "TORONTO ON X5V 2T6")  # حرف اول انتاریو نیست
        self.assertFalse(r.valid)

    def test_zero_for_o_in_province(self):
        r = parse("123 EXAMPLE AVE", "TORONTO 0N M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.province, "ON")


class RejectionTests(SimpleTestCase):
    def test_nothing_is_invented_from_unrelated_text(self):
        for text in ("", "HELLO WORLD", "DRIVER'S LICENCE\nA1234-56789-01234\nDOB 1985/03/01"):
            r = licence.parse_licence_text(text)
            self.assertFalse(r.valid)
            self.assertEqual((r.address, r.city, r.postal), ("", "", ""))

    def test_other_province_is_not_accepted(self):
        r = parse("123 EXAMPLE AVE", "CALGARY AB M5V 2T6")
        self.assertFalse(r.valid)

    def test_missing_street_line_is_rejected(self):
        self.assertFalse(parse("TORONTO ON M5V 2T6").valid)

    def test_street_line_without_a_number_is_rejected(self):
        self.assertFalse(parse("SAMPLE NAME", "TORONTO ON M5V 2T6").valid)

    def test_dob_only_next_to_its_label_and_must_be_a_real_date(self):
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "ISS 2020/05/05", "EXP 2028/03/01")
        self.assertIsNone(r.birth_date)
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "DOB 1985/02/30")
        self.assertIsNone(r.birth_date)


# ---------- سمت سرور: خواندن، پیشنهاد، تأیید ----------
import json
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentReading
from dastyar.passport_renewal import form001, form001_ops as ops

from . import factories as f
from .test_info_block import jpeg, passport_image

LICENCE_TEXT = "DRIVER'S LICENCE\nRAD,SAMPLE\n123 EXAMPLE AVE UNIT 4\nTORONTO ON M5V 2T6\nDOB 1985/03/01"


class LicenceServerTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-licence-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.att = docs.upload_document(
            self.resp, self.case.documents.get(item__code="photo_id"), SimpleUploadedFile("l.jpg", jpeg(passport_image())),
        )
        self.url = reverse("form001_licence_reading", args=[self.case.pk, self.att.pk])

    def post(self, body, user=None):
        self.client.force_login((user or self.resp).user)
        return self.client.post(self.url, json.dumps(body), content_type="application/json")

    def test_valid_text_is_saved_and_becomes_unconfirmed_suggestions_that_need_review(self):
        r = self.post({"text": LICENCE_TEXT, "total_ms": 900})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["valid"] and r.json()["saved"])
        reading = DocumentReading.objects.get(case=self.case, kind="licence")
        self.assertNotIn("EXAMPLE AVE UNIT", json.dumps(reading.data))  # متن خام ذخیره نمی‌شود
        sug = form001.suggest(self.case, {})
        self.assertEqual([sug[k]["value"] for k in ("address", "unit", "city", "province", "postal")],
                         ["123 EXAMPLE AVE", "4", "TORONTO", "ON", "M5V 2T6"])
        self.assertTrue(all(sug[k]["needs_review"] for k in ("address", "city", "postal")))
        self.assertIn("معتبر و به‌روز", sug["address"]["source"])
        self.assertEqual(Form001DraftCount(self.case), 0)  # بدون تأیید چیزی ذخیره نشده

    def test_accepting_stores_values_and_requires_separate_review(self):
        self.post({"text": LICENCE_TEXT})
        draft = ops.accept_suggestions(self.resp, self.case, ["address", "city", "province", "postal"])
        self.assertEqual((draft.address, draft.city, draft.province, draft.postal), ("123 EXAMPLE AVE", "TORONTO", "ON", "M5V 2T6"))
        self.assertIn("address", draft.needs_review)

    def test_dry_run_and_invalid_text_create_no_suggestion(self):
        self.post({"text": LICENCE_TEXT, "dry_run": True})
        self.assertFalse(DocumentReading.objects.filter(kind="licence").exists())
        r = self.post({"text": "HELLO WORLD"})
        self.assertFalse(r.json()["valid"])
        self.assertEqual(form001.suggest(self.case, {}).get("address"), None)

    def test_only_the_licence_item_and_only_editors(self):
        passport = docs.upload_document(
            self.resp, self.case.documents.get(item__code="passport_bio_page"), SimpleUploadedFile("p.jpg", jpeg(passport_image())),
        )
        self.client.force_login(self.resp.user)
        url = reverse("form001_licence_reading", args=[self.case.pk, passport.pk])
        self.assertEqual(self.client.post(url, json.dumps({"text": LICENCE_TEXT}), content_type="application/json").status_code, 404)
        other = f.responsible(f.office())
        self.assertEqual(self.post({"text": LICENCE_TEXT}, user=other).status_code, 404)

    def test_form_page_shows_the_licence_reader_only_with_a_licence(self):
        self.client.force_login(self.resp.user)
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        self.assertContains(page, "data-licence-reader")
        self.att.set_aside_at = __import__("django.utils.timezone", fromlist=["now"]).now()
        self.att.save(update_fields=["set_aside_at"])
        self.assertNotContains(self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile"), "data-licence-reader")


def Form001DraftCount(case):
    from dastyar.passport_renewal.models import Form001Draft
    return Form001Draft.objects.filter(case=case).exclude(address="").count()


class CardLayoutTests(SimpleTestCase):
    """متن ستون کناری کارت (مثل «DD/REF») که خواندن یک‌تکه به خط نشانی یا شهر می‌چسباند."""

    def test_postal_code_followed_by_text_from_the_next_column(self):
        r = parse("AHMADI,", "MARYAM", "1203-45 SAMPLEVIEW CRES", "TORONTO, ON M5V 2T6 5 DD/REF PX4471", "4d NUMBER/NUMERO")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit, r.city, r.province, r.postal),
                         ("1203-45 SAMPLEVIEW CRES", "", "TORONTO", "ON", "M5V 2T6"))

    def test_side_column_line_between_street_and_city_is_not_taken_as_the_street(self):
        r = parse("NAME/NOM", "AHMADI,", "MARYAM", "1203-45 SAMPLEVIEW CRES", "5 DD/REF PX4471", "TORONTO, ON M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.address, "1203-45 SAMPLEVIEW CRES")

    def test_postal_code_mid_line_needs_the_province_right_before_it(self):
        self.assertFalse(parse("123 EXAMPLE AVE", "TORONTO M5V 2T6 ON").valid)


class RealCardNoiseTests(SimpleTestCase):
    """تکه‌های اضافه‌ای که طرح امنیتی کارت واقعی به متن می‌چسباند (آزمون دفتر ۲۴ دسامبر؛ نشانی‌ها خیالی‌اند)."""

    def test_short_noise_after_the_street_type_is_dropped(self):
        r = parse("77 SAMPLE VALLEY LANE OH", "MARKHAM, ON, L3R 1A1")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.address, "77 SAMPLE VALLEY LANE")

    def test_direction_after_the_street_type_stays(self):
        self.assertEqual(parse("12 SAMPLE ST W", "TORONTO ON M5V 2T6").address, "12 SAMPLE ST W")

    def test_house_number_split_by_a_space_is_joined(self):
        self.assertEqual(parse("5 63 SAMPLE VALLEY LANE", "MARKHAM ON L3R 1A1").address, "563 SAMPLE VALLEY LANE")

    def test_noise_before_the_city_is_dropped_but_saint_stays(self):
        self.assertEqual(parse("77 SAMPLE RD", "HE MARKHAM, ON, L3R 1A1").city, "MARKHAM")
        self.assertEqual(parse("77 SAMPLE RD", "ST CATHARINES ON L2R 1A1").city, "ST CATHARINES")

    def test_vote_takes_the_value_most_reads_agree_on(self):
        reads = [parse("5 63 SAMPLE LANE", "XY MARKHAM ON L3R 1A1"),
                 parse("663 SAMPLE LANE", "MARKHAM ON L3R 1A1"),
                 parse("563 SAMPLE LANE", "MARKHAM ON L3R 1A1"),
                 parse("563 SAMPLE LANE", "MARKHAM ON L3R 1A1"),
                 parse("nothing here")]
        r = licence.vote(reads)
        self.assertTrue(r.valid)
        self.assertEqual((r.address, r.city, r.postal), ("563 SAMPLE LANE", "MARKHAM", "L3R 1A1"))
        self.assertEqual(r.reads, 4)

    def test_vote_with_no_valid_read_returns_the_first_result(self):
        r = licence.vote([parse("nothing"), parse("still nothing")])
        self.assertFalse(r.valid)

    def test_reads_without_a_street_line_still_vote_for_city_and_postal_code(self):
        reads = [parse("77 SAMPLE LANE", "XY Z MARKHAM ON L3R 1A1"),
                 parse("SAMPLE", "MARKHAM ON L3R 1A1"),
                 parse("NAME/NOM", "MARKHAM, ON, L3R 1A1")]
        self.assertFalse(reads[1].valid)
        r = licence.vote(reads)
        self.assertEqual((r.address, r.city, r.postal), ("77 SAMPLE LANE", "MARKHAM", "L3R 1A1"))
