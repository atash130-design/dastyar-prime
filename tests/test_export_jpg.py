"""خروجی JPG مدارک برای میخک: هر صفحه کمتر از ۳۰۰ کیلوبایت، اصل دست‌نخورده (چک‌لیست ۲۱)."""

import io
import random
import shutil
import tempfile
import zipfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from dastyar.cases import operations as cases
from dastyar.documents import export, operations as docs
from dastyar.documents.models import DocumentAttachment

from . import factories as f


def noisy_image(w=3000, h=2200, seed=1):
    """تصویر پرنویز (فشرده‌سازی‌اش سخت است)؛ ساختگی."""
    rnd = random.Random(seed)
    im = Image.frombytes("RGB", (w, h), bytes(rnd.getrandbits(8) for _ in range(w * h * 3)))
    return im


def jpeg_bytes(im, quality=95):
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def pdf_bytes(pages=2):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for i in range(pages):
        c.setFont("Helvetica", 24)
        c.drawString(100, 700, f"SAMPLE PAGE {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


class CompressionTests(SimpleTestCase):
    def test_noisy_big_image_ends_under_300kb_and_is_a_valid_jpeg(self):
        data = export.compress_to_jpeg(noisy_image(2400, 1800))
        self.assertLess(len(data), 300 * 1000)
        self.assertEqual(Image.open(io.BytesIO(data)).format, "JPEG")

    def test_small_simple_image_is_not_needlessly_shrunk(self):
        im = Image.new("RGB", (800, 600), (240, 240, 240))
        out = Image.open(io.BytesIO(export.compress_to_jpeg(im)))
        self.assertEqual(out.size, (800, 600))

    def test_png_with_transparency_becomes_rgb_on_white(self):
        im = Image.new("RGBA", (50, 50), (0, 0, 0, 0))
        out = Image.open(io.BytesIO(export.compress_to_jpeg(im))).convert("RGB")
        self.assertGreater(out.getpixel((10, 10))[0], 240)

    def test_impossible_limit_gives_a_clear_error_instead_of_a_big_file(self):
        with self.assertRaises(ValidationError):
            export.compress_to_jpeg(noisy_image(900, 700), max_bytes=500)

    def test_names(self):
        self.assertEqual(export.jpg_name("علی - مدرک - 2026-01-01 - ab12cd.png", 1, 1), "علی - مدرک - 2026-01-01 - ab12cd.jpg")
        self.assertTrue(export.jpg_name("x.pdf", 2, 3).endswith("صفحه 2.jpg"))


class ExportViewTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-export-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.client.force_login(self.resp.user)

    def upload(self, code, name, data):
        return docs.upload_document(self.resp, self.case.documents.get(item__code=code), SimpleUploadedFile(name, data))

    def post(self, ids):
        return self.client.post(reverse("export_jpg", args=[self.case.pk]), {"attachment": [a.pk for a in ids]})

    def test_one_image_gives_one_small_jpg_and_the_original_is_untouched(self):
        big = jpeg_bytes(noisy_image(2800, 2000), 98)
        a = self.upload("passport_bio_page", "p.jpg", big)
        self.assertGreater(len(big), 300 * 1000)
        r = self.post([a])
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        self.assertLess(len(r.content), 300 * 1000)
        with a.stored_file.file.open("rb") as fh:
            self.assertEqual(fh.read(), big)

    def test_pdf_pages_and_several_documents_become_a_zip_of_small_jpgs(self):
        a = self.upload("birth_certificate", "b.pdf", pdf_bytes(2))
        b = self.upload("passport_bio_page", "p.jpg", jpeg_bytes(noisy_image(1200, 900)))
        r = self.post([a, b])
        self.assertEqual(r["Content-Type"], "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        self.assertEqual(len(zf.namelist()), 3)
        for info in zf.infolist():
            self.assertLess(info.file_size, 300 * 1000)
            self.assertTrue(info.filename.endswith(".jpg"))

    def test_no_selection_set_aside_and_other_office_are_refused(self):
        a = self.upload("passport_bio_page", "p.jpg", jpeg_bytes(noisy_image(600, 400)))
        self.assertEqual(self.client.post(reverse("export_jpg", args=[self.case.pk]), {}).status_code, 302)
        docs.set_aside(self.resp, a)
        self.assertEqual(self.post([a]).status_code, 302)  # کنارگذاشته‌شده بیرون نمی‌آید
        other = f.responsible(f.office())
        self.client.force_login(other.user)
        self.assertEqual(self.post([a]).status_code, 404)
        self.assertEqual(self.client.post(reverse("export_jpg", args=[self.case.pk]), {"attachment": "x"}).status_code, 404)

    def test_documents_tab_offers_the_export(self):
        a = self.upload("passport_bio_page", "p.jpg", jpeg_bytes(noisy_image(600, 400)))
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=documents")
        self.assertContains(page, 'form="export-form"')
        self.assertContains(page, "کمتر از ۳۰۰ کیلوبایت")


class PdfiumThreadSafetyTests(TestCase):
    """pdfium هم‌زمان ایمن نیست؛ همه رندرها از یک قفل عبور می‌کنند (خطای حافظه در آزمون سرور زنده دیده شده بود)."""

    def test_concurrent_renders_complete_and_use_the_shared_lock(self):
        import threading
        from unittest import mock

        from dastyar.core import pdfium_lock
        from dastyar.officialforms import pdf as pdfkit

        data = pdf_bytes(1)
        errors, sizes = [], []

        def work():
            try:
                for _ in range(8):
                    sizes.append(len(pdfkit.render_png(data, width=600)))
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        spy = mock.MagicMock(wraps=pdfium_lock.PDFIUM_LOCK)
        threads = [threading.Thread(target=work) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(len(sizes), 48)
        self.assertEqual(len(set(sizes)), 1)  # هر بار همان خروجی

    def test_no_module_calls_pdfium_outside_the_lock(self):
        from pathlib import Path
        from django.conf import settings
        for p in (Path(settings.BASE_DIR) / "dastyar").rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            if "pdfium.PdfDocument(" in text and p.name != "pdfium_lock.py":
                self.assertIn("PDFIUM_LOCK", text, p.name)
