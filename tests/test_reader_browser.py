"""
خواندن واقعی MRZ با Tesseract.js در Chromium واقعی روی سرور زنده (docs/cto-answers-13.md).

گذرنامه ساختگی: MRZ نمونه ICAO (کشور و نام خیالی) به‌صورت تصویر رسم می‌شود؛ هیچ مدرک واقعی در کار نیست.
(آزمون واقعی با مدرک واقعی فقط در دفتر و توسط خود دفتر انجام می‌شود؛ A09 تا آن موقع «آزمایش‌نشده» می‌ماند.)

می‌سنجد: خواندن درست کار می‌کند؛ هر درخواست شبکه فقط به خود اپ می‌رود (بدون CDN)؛ تصویر هرگز به سرور
فرستاده نمی‌شود؛ موتور فقط با کلیک بارگذاری می‌شود؛ لغو و شکست درست‌اند. اگر node، playwright یا مرورگر نباشد skip.
"""

import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image, ImageDraw, ImageFont

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentReading

from . import factories as f

SCRIPT = Path(__file__).resolve().parent / "browser" / "reader_check.js"
PASSWORD = "x-Test-Pass-123"
L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def passport_with_mrz(lines=(L1, L2)):
    """صفحه مشخصات ساختگی: عکس، چند فیلد خیالی و MRZ در پایین."""
    w, h = 1500, 1050
    im = Image.new("RGB", (w, h), (246, 244, 238))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 80, 380, 520], fill=(160, 170, 190))
    label = ImageFont.truetype(FONT, 34)
    for i, text in enumerate(("SURNAME ERIKSSON", "GIVEN NAMES ANNA MARIA", "NATIONALITY UTO", "DATE OF BIRTH 12 AUG 74")):
        d.text((440, 110 + i * 90), text, fill=(30, 30, 40), font=label)
    if lines:
        font = ImageFont.truetype(FONT, 47)
        for i, line in enumerate(lines):
            d.text((60, 800 + i * 80), line, fill=(15, 15, 15), font=font)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def pdf_with_text_mrz():
    """PDF با متن قابل‌استخراج MRZ (بدون نیاز به OCR)."""
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 420))
    c.setFont("Courier-Bold", 11)
    c.drawString(20, 380, "PASSPORT SPECIMEN - FICTIONAL")
    c.drawString(20, 90, L1)
    c.drawString(20, 70, L2)
    c.save()
    return buf.getvalue()


def pdf_with_image_only_mrz():
    """PDF که فقط تصویر صفحه است؛ متن ندارد و باید OCR شود."""
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 420))
    c.drawImage(ImageReader(io.BytesIO(passport_with_mrz())), 0, 0, width=600, height=420)
    c.save()
    return buf.getvalue()


class ReaderInTheRealBrowserTests(StaticLiveServerTestCase):
    # بعد از هر آزمون جنگو جدول‌ها را خالی می‌کند، از جمله ردیف خدمت‌هایی که مهاجرت ساخته؛ این داده را برمی‌گرداند
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp(prefix="dastyar-reader-")
        cls._override = override_settings(PRIVATE_MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def run_scenario(self, scenario, image, filename="passport.jpg"):
        if shutil.which("node") is None:
            self.skipTest("node در دسترس نیست")
        office = f.office(title="دفتر آزمایش خواندن")
        member = f.responsible(office)
        customer = f.customer(office, "RAD", "راد")
        customer.first_name_en = customer.last_name_en = ""
        customer.latin_name_source = ""
        customer.save()
        case, _ = cases.open_case(member, customer, f.passport_service())
        att = docs.upload_document(member, case.documents.get(item__code="passport_bio_page"),
                                   SimpleUploadedFile(filename, image))
        env = dict(os.environ)
        env.update({
            "BASE": self.live_server_url, "USERNAME_": member.user.username, "PASSWORD_": PASSWORD, "SCENARIO": scenario,
            "CASE_URL": reverse("case_detail", args=[case.pk]) + f"?tab=profile&view={att.pk}",
        })
        result = subprocess.run(["node", str(SCRIPT)], capture_output=True, text=True, timeout=330, env=env)
        if result.returncode == 3 or "NO_PLAYWRIGHT" in result.stdout or "NO_BROWSER" in result.stdout:
            self.skipTest("playwright یا مرورگر Chromium در دسترس نیست")
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout.strip().splitlines()[-1]), case

    def assert_only_the_app_was_contacted(self, out):
        app_host = urlparse(self.live_server_url).netloc
        for r in out["requests"]:
            host = urlparse(r["url"]).netloc
            if r["url"].startswith(("data:", "blob:")):
                continue
            self.assertEqual(host, app_host, f"درخواست بیرونی: {r['url']}")  # هیچ CDN یا سرویس بیرونی
        self.assertFalse([r for r in out["requests"] if "jsdelivr" in r["url"] or "unpkg" in r["url"]])

    def test_reads_the_mrz_in_the_browser_and_only_offers_suggestions(self):
        out, case = self.run_scenario("ok", passport_with_mrz())
        # ۱) موتور فقط با کلیک بارگذاری می‌شود، نه با باز شدن صفحه
        self.assertFalse(out["engineLoadedBeforeClick"])
        # ۲) خواندن موفق، با رقم‌های کنترل
        self.assertIn("✓ خوانده شد", out["status"], out["status"])
        reading = DocumentReading.objects.get(case=case)
        self.assertTrue(reading.valid, reading.data)
        self.assertEqual((reading.data["surname"], reading.data["given_names"]), ("ERIKSSON", "ANNA MARIA"))
        self.assertEqual(reading.data["passport_number"], "L898902C3")
        # ۳) اندازه‌گیری برای هدف سرعت (بدون عدد فرضی؛ فقط ثبت)
        self.assertGreater(reading.total_ms, 0)
        self.assertGreater(reading.load_ms, 0)
        self.assertGreater(reading.recognize_ms, 0)
        self.assertIn("Chrome", reading.client_info)
        # ۴) پیشنهاد: پیش‌پُر ولی تأییدنشده و ذخیره‌نشده
        after = out["after"]
        self.assertEqual(after["first_en"]["value"], "ANNA MARIA")
        self.assertEqual(after["last_en"]["value"], "ERIKSSON")
        self.assertIn("is-suggested", after["first_en"]["cls"])
        self.assertEqual(after["father_en"]["value"], "")  # هیچ منبعی ندارد
        self.assertEqual(after["birth_date"]["value"], "")  # تاریخ میلادی هرگز شمسی نمی‌شود
        case.refresh_from_db()
        self.assertEqual(case.form001.first_en, "")  # بدون تأیید ذخیره نشده

    def test_nothing_leaves_the_app_and_the_image_is_never_uploaded(self):
        out, _ = self.run_scenario("ok", passport_with_mrz())
        self.assert_only_the_app_was_contacted(out)
        posts = [r for r in out["requests"] if r["method"] == "POST" and "/reading/" in r["url"]]
        self.assertGreaterEqual(len(posts), 1)
        for r in posts:
            self.assertIn("application/json", r["contentType"])
            self.assertLess(r["postLen"], 2000, "فقط دو ردیف متن MRZ؛ نه تصویر")
        self.assertFalse([r for r in out["requests"] if r["method"] == "POST" and "/reading/" not in r["url"]
                          and "/login/" not in r["url"]])
        # موتور از خود اپ آمد
        urls = " ".join(r["url"] for r in out["requests"])
        for part in ("/static/dastyar/ocr/tesseract.min.js", "/static/dastyar/ocr/worker.min.js",
                     "/static/dastyar/ocr/lang/eng.traineddata.gz"):
            self.assertIn(part, urls)
        self.assertFalse(out["consoleErrors"], out["consoleErrors"])

    def test_no_mrz_in_the_image_leaves_the_fields_empty_with_a_clear_reason(self):
        out, case = self.run_scenario("blank", passport_with_mrz(lines=None))
        self.assertRegex(out["status"], "خوانده نشد|پیدا نشد", out["status"])
        self.assertNotIn("✓", out["status"])
        self.assertFalse(DocumentReading.objects.filter(case=case, valid=True).exists())
        case.refresh_from_db()
        self.assertEqual(case.form001.first_en, "")
        self.assert_only_the_app_was_contacted(out)

    def test_cancel_stops_without_saving_anything(self):
        out, case = self.run_scenario("cancel", passport_with_mrz())
        self.assertIn("لغو شد", out["status"])
        self.assertIn("چیزی ذخیره نشد", out["status"])
        self.assertTrue(out["startVisibleAfterCancel"])
        self.assertFalse(DocumentReading.objects.filter(case=case).exists())

    def test_a_wrong_check_digit_printed_in_the_image_is_rejected_never_corrected(self):
        """رقم کنترل شماره گذرنامه در خود تصویر غلط است: OCR درست می‌خواند، رقم کنترل رد می‌کند، چیزی ساخته نمی‌شود."""
        bad = L2[:9] + "5" + L2[10:]  # ۶ ← ۵
        out, case = self.run_scenario("blank", passport_with_mrz(lines=(L1, bad)))
        self.assertIn("خوانده نشد", out["status"])
        self.assertNotIn("✓", out["status"])
        readings = DocumentReading.objects.filter(case=case)
        self.assertTrue(readings.exists())  # برای اندازه‌گیری ثبت می‌شود
        self.assertFalse(readings.filter(valid=True).exists())
        case.refresh_from_db()
        self.assertEqual((case.form001.first_en, case.form001.last_en), ("", ""))
        self.assertFalse(case.office.action_logs.filter(action="form001.reading_accepted").exists())

    def test_pdf_with_extractable_text_is_read_by_pdfjs_without_loading_the_ocr_engine(self):
        out, case = self.run_scenario("ok", pdf_with_text_mrz(), filename="passport.pdf")
        self.assertIn("✓ خوانده شد", out["status"], out["status"])
        reading = DocumentReading.objects.get(case=case)
        self.assertTrue(reading.valid)
        self.assertEqual(reading.method, "pdf_text")
        urls = " ".join(r["url"] for r in out["requests"])
        self.assertIn("/static/dastyar/ocr/pdfjs/pdf.min.mjs", urls)
        self.assertNotIn("traineddata", urls)  # متن PDF بود؛ موتور OCR لازم نشد
        self.assertNotIn("tesseract-core", urls)
        self.assert_only_the_app_was_contacted(out)
        self.assertEqual(out["after"]["last_en"]["value"], "ERIKSSON")

    def test_pdf_that_is_only_a_picture_is_rendered_by_pdfjs_and_read_by_ocr(self):
        out, case = self.run_scenario("ok", pdf_with_image_only_mrz(), filename="passport.pdf")
        self.assertIn("✓ خوانده شد", out["status"], out["status"])
        reading = DocumentReading.objects.get(case=case)
        self.assertTrue(reading.valid)
        self.assertEqual(reading.method, "ocr")
        urls = " ".join(r["url"] for r in out["requests"])
        self.assertIn("/static/dastyar/ocr/pdfjs/pdf.min.mjs", urls)
        self.assertIn("eng.traineddata.gz", urls)
        self.assert_only_the_app_was_contacted(out)


    # گزارش آزمون دفتر ۱ دسامبر: خواندن نباید بی‌پایان بشمارد؛ یا نتیجه می‌دهد یا خطای روشن.
    def test_a_missing_engine_file_is_named_in_a_clear_error_and_nothing_hangs(self):
        out, case = self.run_scenario("missing", passport_with_mrz())
        self.assertIn("eng.traineddata.gz", out["status"])
        self.assertIn("404", out["status"])
        self.assertIn("دست‌نخورده", out["status"])
        self.assertLess(out["elapsedMs"], 30000)
        self.assertFalse(DocumentReading.objects.filter(case=case).exists())

    def test_a_stalled_download_ends_with_a_timeout_message_not_an_endless_counter(self):
        out, case = self.run_scenario("stall", passport_with_mrz())
        self.assertIn("بیش از 3 ثانیه", out["status"])
        self.assertIn("متوقف شد", out["status"])
        self.assertLess(out["elapsedMs"], 60000)
        self.assertFalse(DocumentReading.objects.filter(case=case).exists())
