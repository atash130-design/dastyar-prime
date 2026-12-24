"""
خواندن متن چاپی گذرنامه روی سرور (passport_ocr) و قاعده‌های تازه passport_viz (۲۳ دسامبر ۲۰۲۶).

در آزمون دفتر خواندن فارسی داخل مرورگر روی گذرنامه واقعی هیچ مقداری نداد. دو علت پیدا شد:
۱) گذرنامه‌های جدید «تاریخ و محل تولد» را در یک سطر دارند که تحلیل‌گر نمی‌شناخت؛
۲) خواندن فارسی مرورگر ضعیف بود. حالا متن چاپی روی سرور با Tesseract خوانده می‌شود.
تصویرها ساختگی‌اند (نام و شماره‌ها خیالی) و همین‌جا ساخته می‌شوند.
"""
import datetime
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents import passport_ocr
from dastyar.documents.models import DocumentReading
from dastyar.documents.passport_viz import parse_viz

from . import factories as f
from .test_info_block import jpeg, passport_image
from .test_reading import L1, L2

BIRTH = datetime.date(1990, 5, 20)  # = ۱۳۶۹/۰۲/۳۰
FONT = Path(__file__).resolve().parent.parent / "dastyar" / "officialforms" / "fonts" / "Vazirmatn-Regular.ttf"


class CombinedBirthLineTests(SimpleTestCase):
    """سطر «تاریخ و محل تولد» گذرنامه‌های جدید، با ترتیب درست یا برعکسِ OCR."""

    def test_date_then_place(self):
        line = "تاریخ و محل تولد: ۱۳۶۹/۰۲/۳۰ - تهران ۲۴۳۴ - 20/05/1990 :81"
        v = parse_viz("", [line, line], BIRTH)
        self.assertEqual((v["birth_date"], v["birth_place"]), ("1369/02/30", "تهران"))

    def test_place_then_date(self):
        line = "تاریخ و محل تولد: تهران - ۱۳۶۹/۰۲/۳۰"
        v = parse_viz("", [line, line], BIRTH)
        self.assertEqual((v["birth_date"], v["birth_place"]), ("1369/02/30", "تهران"))

    def test_combined_line_does_not_confuse_the_single_labels(self):
        text = "نام پدر: رضا\nتاریخ و محل تولد: ۱۳۶۹/۰۲/۳۰ - تهران"
        v = parse_viz("", [text, text], BIRTH)
        self.assertEqual((v["father"], v["birth_place"]), ("رضا", "تهران"))

    def test_wrong_date_is_still_never_proposed(self):
        line = "تاریخ و محل تولد: ۱۳۶۹/۰۲/۲۰ - تهران"
        self.assertNotIn("birth_date", parse_viz("", [line, line], BIRTH))


class AgreementTests(SimpleTestCase):
    def test_two_agreeing_reads_are_enough_when_a_third_read_saw_nothing(self):
        v = parse_viz("", ["نام پدر: رضا", "", "نام پدر: رضا"], None)
        self.assertEqual(v["father"], "رضا")

    def test_majority_wins_when_one_read_differs_by_a_letter(self):
        v = parse_viz("", ["نام پدر: رضا", "نام پدر: رضی", "نام پدر: رضا"], None)
        self.assertEqual(v["father"], "رضا")

    def test_a_tie_leaves_the_field_empty(self):
        v = parse_viz("", ["نام پدر: رضا", "نام پدر: رضی", "نام پدر: رضا", "نام پدر: رضی"], None)
        self.assertNotIn("father", v)

    def test_one_read_is_never_enough(self):
        self.assertNotIn("father", parse_viz("", ["نام پدر: رضا", "", ""], None))


def fake_passport_jpeg():
    """صفحه مشخصات ساختگی به سبک گذرنامه ایرانی (ستون لاتین چپ، ستون فارسی راست)."""
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1800, 1250
    img = Image.new("RGB", (W, H), (236, 232, 222))
    d = ImageDraw.Draw(img)
    en = ImageFont.truetype(str(FONT), 30)
    fa = ImageFont.truetype(str(FONT), 34)
    d.rectangle([60, 260, 470, 800], fill=(200, 200, 200))
    rows = [
        ("Passport No: X12345678", "شماره ملی: ۰۰۱-۲۳۴۵۶۷-۹"),
        ("Surname: AHMADI", "نام خانوادگی: احمدی"),
        ("Name: ALI", "نام: علی"),
        ("Father's Name: REZA", "نام پدر: رضا"),
        ("Date & Place of Birth: 20/05/1990 - TEHRAN", "تاریخ و محل تولد: ۱۳۶۹/۰۲/۳۰ - تهران"),
        ("Sex: M", "جنسیت: مرد        شماره شناسنامه: ۴۸۲۱"),
    ]
    y = 170
    for left, right in rows:
        d.text((520, y), left, font=en, fill=(30, 30, 60))
        width = d.textlength(right, font=fa, direction="rtl")
        d.text((W - 60 - width, y - 4), right, font=fa, fill=(30, 30, 60), direction="rtl")
        y += 72
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def _can_render_persian():
    try:
        from PIL import features
        return features.check("raqm") and FONT.exists()
    except Exception:
        return False


class _File:
    def __init__(self, data):
        self.data = data

    def open(self, mode="rb"):
        return io.BytesIO(self.data)


class _Stored:
    is_pdf = False

    def __init__(self, data):
        self.working_file = _File(data)


@unittest.skipUnless(passport_ocr.available(), "Tesseract با زبان fas و eng روی این دستگاه نیست")
@unittest.skipUnless(_can_render_persian(), "ساخت تصویر فارسی (raqm) روی این دستگاه ممکن نیست")
class ServerReadingTests(SimpleTestCase):
    def test_reads_the_printed_persian_column_of_a_fake_passport(self):
        texts = passport_ocr.read_printed(_Stored(fake_passport_jpeg()))
        self.assertIsNotNone(texts)
        self.assertEqual(len(texts["viz_persian"]), 5)
        v = parse_viz(texts["viz_latin"], texts["viz_persian"], BIRTH)
        self.assertEqual(v.get("father"), "رضا")
        self.assertEqual(v.get("birth_place"), "تهران")
        self.assertEqual(v.get("birth_date"), "1369/02/30")
        self.assertEqual(v.get("birth_number"), "4821")
        self.assertEqual(v.get("father_en"), "REZA")


class ServerReadingSwitchTests(SimpleTestCase):
    def test_turned_off_by_setting(self):
        with override_settings(PASSPORT_SERVER_OCR=False):
            self.assertFalse(passport_ocr.available())
            self.assertIsNone(passport_ocr.read_printed(_Stored(b"")))

    def test_broken_image_gives_no_suggestion_instead_of_an_error(self):
        with mock.patch.object(passport_ocr, "available", return_value=True):
            self.assertIsNone(passport_ocr.read_printed(_Stored(b"not an image")))


SERVER_TEXT = "نام پدر: رضا\nتاریخ و محل تولد: ۱۳۵۳/۰۵/۲۱ - تهران\nشماره شناسنامه: ۴۸۲۱"


class EndpointUsesServerReadingTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-server-ocr-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.att = docs.upload_document(
            self.resp, self.case.documents.get(item__code="passport_bio_page"),
            SimpleUploadedFile("p.jpg", jpeg(passport_image())),
        )
        self.url = reverse("form001_reading", args=[self.case.pk, self.att.pk])
        self.client.force_login(self.resp.user)

    def post(self, body):
        return self.client.post(self.url, json.dumps(body), content_type="application/json")

    def test_server_text_is_used_instead_of_browser_text(self):
        server = {"viz_latin": "", "viz_persian": [SERVER_TEXT, SERVER_TEXT, ""]}
        with mock.patch.object(passport_ocr, "read_printed", return_value=server) as read:
            r = self.post({"line1": L1, "line2": L2, "viz_persian": ["نام پدر: حسن", "نام پدر: حسن"]})
        self.assertEqual(r.status_code, 200, r.content)
        read.assert_called_once()
        data = DocumentReading.objects.get().data
        self.assertEqual(data["viz_source"], "server")
        self.assertEqual(data["viz"]["father"], "رضا")
        self.assertEqual(data["viz"]["birth_place"], "تهران")
        self.assertEqual(data["viz"]["birth_date"], "1353/05/21")
        self.assertNotIn("نام پدر", json.dumps(data, ensure_ascii=False))  # متن خام ذخیره نمی‌شود

    def test_browser_text_is_the_fallback_when_the_server_cannot_read(self):
        with mock.patch.object(passport_ocr, "read_printed", return_value=None):
            self.post({"line1": L1, "line2": L2, "viz_persian": ["نام پدر: حسن", "نام پدر: حسن"]})
        data = DocumentReading.objects.get().data
        self.assertEqual((data["viz_source"], data["viz"]["father"]), ("browser", "حسن"))

    def test_dry_run_and_invalid_reads_never_run_the_server_reading(self):
        with mock.patch.object(passport_ocr, "read_printed") as read:
            self.post({"line1": L1, "line2": L2, "dry_run": True})
            self.post({"line1": L1, "line2": L2[:-1] + "9"})
        read.assert_not_called()


class GarbledLabelTests(SimpleTestCase):
    """شکل‌های ناخوانای برچسب‌ها که روی گذرنامه واقعی دیده شد (متن‌ها خیالی‌اند)."""

    def test_combined_birth_line_with_plus_separator_and_garbled_first_word(self):
        line = "تارخ و محل تولد: تهران + ۱۳۶۹/۰۲/۳۰"
        v = parse_viz("", [line, line], BIRTH)
        self.assertEqual((v.get("birth_place"), v.get("birth_date")), ("تهران", "1369/02/30"))

    def test_combined_line_with_hash_separator_and_two_garbled_words(self):
        line = "و ثس و مح تولد: تهران # ۱۳۶۹/۰۲/۳۰"
        v = parse_viz("", [line, line, "چیز دیگر"], BIRTH)
        self.assertEqual((v.get("birth_place"), v.get("birth_date")), ("تهران", "1369/02/30"))

    def test_birth_date_matching_the_mrz_is_found_without_any_label(self):
        v = parse_viz("", ["سطر ناخوانا ۱۳۶۹/۰۲/۳۰ چیز"], BIRTH)
        self.assertEqual(v.get("birth_date"), "1369/02/30")

    def test_unlabelled_date_that_differs_from_the_mrz_is_not_proposed(self):
        self.assertNotIn("birth_date", parse_viz("", ["۱۳۶۹/۰۲/۲۹", "۱۳۶۹/۰۲/۲۹"], BIRTH))

    def test_father_label_with_one_wrong_letter(self):
        v = parse_viz("", ["نام بدر: رضا", "نام پدز: رضا"], None)
        self.assertEqual(v.get("father"), "رضا")

    def test_national_id_without_readable_label_needs_a_valid_check_digit_and_two_reads(self):
        good, bad = "0010350829", "0010350820"
        self.assertEqual(parse_viz("", [f"؟؟ {good}", f"xx {good}"], None).get("national_id"), good)
        self.assertNotIn("national_id", parse_viz("", [f"؟؟ {bad}", f"xx {bad}"], None))
        self.assertNotIn("national_id", parse_viz("", [f"؟؟ {good}"], None))
