"""
تصویر گذرنامه کنار فیلدها فقط بلوک اطلاعات را نشان می‌دهد، با زوم این و زوم اوت (docs/cto-answers-10.md).
گذرنامه ساختگی: عکس قرمز سمت چپ، بلوک اطلاعات آبی، سطرهای MRZ سبز پایین، بقیه سفید.
"""

import hashlib
import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents import regions
from dastyar.passport_renewal import form001

from . import factories as f

W, H = 1200, 840
RED, BLUE, GREEN = (220, 30, 30), (30, 60, 220), (30, 180, 60)


def passport_image():
    im = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)

    def box(x0, y0, x1, y1, color):
        d.rectangle([x0 * W, y0 * H, x1 * W - 1, y1 * H - 1], fill=color)

    box(0.04, 0.08, 0.31, 0.58, RED)  # عکس
    box(0.34, 0.07, 0.97, 0.68, BLUE)  # بلوک اطلاعات
    box(0.04, 0.78, 0.96, 0.95, GREEN)  # MRZ
    return im


def jpeg(im, **kw):
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92, **kw)
    return buf.getvalue()


def share(im, color):
    """سهم پیکسل‌هایی که به رنگ مورد نظر نزدیک‌اند."""
    px = list(im.convert("RGB").getdata())
    near = sum(1 for p in px if all(abs(p[i] - color[i]) < 70 for i in range(3)))
    return near / len(px)


def pdf_passport():
    from reportlab.pdfgen import canvas

    pw, ph = 600, 420
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(pw, ph))

    def box(x0, y0, x1, y1, color):
        c.setFillColorRGB(*(v / 255 for v in color))
        c.rect(x0 * pw, ph - y1 * ph, (x1 - x0) * pw, (y1 - y0) * ph, stroke=0, fill=1)

    box(0.04, 0.08, 0.31, 0.58, RED)
    box(0.34, 0.07, 0.97, 0.68, BLUE)
    box(0.04, 0.78, 0.96, 0.95, GREEN)
    c.save()
    return buf.getvalue()


class Base(TestCase):
    def setUp(self):
        self._media = tempfile.mkdtemp(prefix="dastyar-info-")
        o = override_settings(PRIVATE_MEDIA_ROOT=self._media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, self._media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office), f.passport_service())
        self.original = jpeg(passport_image())
        self.att = docs.upload_document(
            self.resp, self.case.documents.get(item__code="passport_bio_page"),
            SimpleUploadedFile("passport.jpg", self.original),
        )
        self.url = reverse("form001_info_region", args=[self.case.pk, self.att.pk])

    def crop_image(self, client=None):
        (client or self.client).force_login(self.resp.user)
        r = (client or self.client).get(self.url)
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        return Image.open(io.BytesIO(r.content)).convert("RGB"), r


class CropShowsOnlyTheInfoBlockTests(Base):
    def test_default_region_is_only_the_info_block_not_the_whole_page(self):
        im, r = self.crop_image()
        d = form001.DEFAULT_INFO_REGION
        self.assertAlmostEqual(im.size[0], d["w"] * W, delta=2)
        self.assertAlmostEqual(im.size[1], d["h"] * H, delta=2)
        self.assertLess(im.size[0] * im.size[1], 0.5 * W * H)  # کمتر از نصف صفحه، نه کل صفحه
        self.assertGreater(share(im, BLUE), 0.80)  # بلوک اطلاعات
        self.assertLess(share(im, RED), 0.005)  # عکس گذرنامه نیست
        self.assertLess(share(im, GREEN), 0.005)  # سطرهای MRZ نیستند
        self.assertEqual(r["Cache-Control"], "private, no-store")

    def test_saved_region_is_used_and_reset_goes_back_to_default(self):
        docs.set_focus_region(self.resp, self.att, {"x": 0.04, "y": 0.08, "w": 0.27, "h": 0.50})  # روی عکس
        self.att.refresh_from_db()
        self.assertEqual(self.att.focus_region, {"x": 0.04, "y": 0.08, "w": 0.27, "h": 0.5})
        im, _ = self.crop_image()
        self.assertGreater(share(im, RED), 0.9)
        self.assertLess(share(im, BLUE), 0.01)
        docs.clear_focus_region(self.resp, self.att)
        self.att.refresh_from_db()
        self.assertIsNone(self.att.focus_region)
        self.assertGreater(share(self.crop_image()[0], BLUE), 0.80)
        actions = set(self.office.action_logs.values_list("action", flat=True))
        self.assertTrue({"documents.focus_region_set", "documents.focus_region_cleared"} <= actions)

    def test_original_file_never_changes_and_full_image_stays_available(self):
        docs.set_focus_region(self.resp, self.att, {"x": 0.5, "y": 0.5, "w": 0.3, "h": 0.3})
        self.crop_image()
        with self.att.stored_file.file.open("rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), self.att.stored_file.sha256)
        self.client.force_login(self.resp.user)
        full = self.client.get(reverse("attachment_file", args=[self.case.pk, self.att.pk]))
        self.assertEqual(full.content, self.original)  # تصویر کامل همچنان کامل است
        im = Image.open(io.BytesIO(full.content))
        self.assertEqual(im.size, (W, H))

    def test_exif_rotated_photo_is_cropped_as_the_browser_shows_it(self):
        raw = passport_image().rotate(90, expand=True)  # ذخیره چرخیده + برچسب EXIF = ۶ (۹۰ درجه ساعتگرد)
        exif = Image.Exif()
        exif[0x0112] = 6
        case_doc = self.case.documents.get(item__code="residence")  # نمونه دوم تا با اولی قاطی نشود
        att = docs.upload_document(self.resp, case_doc, SimpleUploadedFile("rot.jpg", jpeg(raw, exif=exif)))
        from dastyar.documents.models import StoredFile

        im, _ = regions.crop_jpeg(StoredFile.objects.get(pk=att.stored_file_id), form001.DEFAULT_INFO_REGION)
        out = Image.open(io.BytesIO(im)).convert("RGB")
        self.assertGreater(share(out, BLUE), 0.80)
        self.assertLess(share(out, RED), 0.005)

    def test_pdf_passport_page_is_cropped_too(self):
        att = docs.upload_document(
            self.resp, self.case.documents.get(item__code="residence"), SimpleUploadedFile("p.pdf", pdf_passport()),
        )
        data, size = regions.crop_jpeg(att.stored_file, form001.DEFAULT_INFO_REGION)
        out = Image.open(io.BytesIO(data)).convert("RGB")
        self.assertGreater(share(out, BLUE), 0.75)
        self.assertLess(share(out, RED), 0.01)
        self.assertLess(share(out, GREEN), 0.01)


class RegionValidationTests(SimpleTestCase):
    def test_valid_region_is_rounded_and_clamped_to_the_image(self):
        self.assertEqual(regions.normalize_region({"x": "0.33333333", "y": 0, "w": 0.9, "h": 0.5}),
                         {"x": 0.3333, "y": 0.0, "w": 0.6667, "h": 0.5})  # از لبه تصویر بیرون نمی‌زند

    def test_invalid_regions_are_rejected(self):
        bad = [
            {}, {"x": 0, "y": 0, "w": 1}, {"x": "a", "y": 0, "w": 1, "h": 1}, {"x": None, "y": 0, "w": 1, "h": 1},
            {"x": -0.1, "y": 0, "w": 0.5, "h": 0.5}, {"x": 1.2, "y": 0, "w": 0.5, "h": 0.5},
            {"x": 0, "y": 0, "w": 0.01, "h": 0.5}, {"x": 0, "y": 0, "w": 0.5, "h": 0.04},
            {"x": float("nan"), "y": 0, "w": 0.5, "h": 0.5}, {"x": 0, "y": 0, "w": float("inf"), "h": 0.5},
        ]
        for region in bad:
            with self.assertRaises(ValidationError, msg=str(region)):
                regions.normalize_region(region)

    def test_default_region_is_valid_and_leaves_the_photo_side_out(self):
        d = regions.normalize_region(form001.DEFAULT_INFO_REGION)
        self.assertGreaterEqual(d["x"], 0.3)  # عکس سمت چپ بیرون است
        self.assertLessEqual(d["y"] + d["h"], 0.75)  # سطرهای MRZ پایین بیرون‌اند
        self.assertIn("passport_bio_page", form001.INFO_BLOCK_ITEMS)


class AccessAndEndpointsTests(Base):
    def test_anonymous_other_office_and_unassigned_colleague(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        outsider = f.responsible(f.office())
        col = f.colleague(self.office)
        for who in (outsider, col):
            self.client.force_login(who.user)
            self.assertEqual(self.client.get(self.url).status_code, 404, who.role)
            r = self.client.post(reverse("form001_info_region_set", args=[self.case.pk, self.att.pk]),
                                 {"x": 0.3, "y": 0.1, "w": 0.5, "h": 0.5})
            self.assertEqual(r.status_code, 404, who.role)
        self.att.refresh_from_db()
        self.assertIsNone(self.att.focus_region)
        cases.assign_case(self.resp, self.case, col)
        self.client.force_login(col.user)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_only_the_passport_page_has_the_info_view_and_not_set_aside_ones(self):
        self.client.force_login(self.resp.user)
        birth = docs.upload_document(self.resp, self.case.documents.get(item__code="birth_certificate"),
                                     SimpleUploadedFile("b.jpg", self.original))
        url = reverse("form001_info_region", args=[self.case.pk, birth.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        docs.set_aside(self.resp, self.att)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_save_region_over_http_with_validation_and_reset(self):
        self.client.force_login(self.resp.user)
        set_url = reverse("form001_info_region_set", args=[self.case.pk, self.att.pk])
        r = self.client.post(set_url, {"x": "0.30", "y": "0.10", "w": "0.60", "h": "0.50"}, follow=True)
        self.assertContains(r, "ناحیه بلوک اطلاعات ذخیره شد")
        self.att.refresh_from_db()
        self.assertEqual(self.att.focus_region, {"x": 0.3, "y": 0.1, "w": 0.6, "h": 0.5})
        r = self.client.post(set_url, {"x": "0.30", "y": "0.10", "w": "0.01", "h": "0.50"}, follow=True)
        self.assertContains(r, "ناحیه خیلی کوچک است")
        self.att.refresh_from_db()
        self.assertEqual(self.att.focus_region["w"], 0.6)  # ناحیه نامعتبر ذخیره نشد
        r = self.client.post(set_url, {"reset": "1"}, follow=True)
        self.assertContains(r, "برگشت")
        self.att.refresh_from_db()
        self.assertIsNone(self.att.focus_region)


class FieldsPageTests(Base):
    def page(self, view=None):
        self.client.force_login(self.resp.user)
        url = reverse("case_detail", args=[self.case.pk]) + "?tab=profile"
        if view:
            url += f"&view={view}"
        return self.client.get(url).content.decode()

    def test_passport_beside_fields_is_the_info_block_with_zoom_controls(self):
        html = self.page()
        region_url = reverse("form001_info_region", args=[self.case.pk, self.att.pk])
        full_url = reverse("attachment_file", args=[self.case.pk, self.att.pk])
        viewer = html[html.index("data-zoom-viewer"):html.index("data-region-editor")]
        self.assertIn(f'src="{region_url}"', viewer)  # نمای کنار فیلدها: فقط بلوک اطلاعات
        self.assertNotIn(f'src="{full_url}"', viewer)  # نه کل صفحه
        self.assertIn("فقط <strong>بلوک اطلاعات</strong> گذرنامه نشان داده می‌شود", html)
        for control in ('data-zoom="in"', 'data-zoom="out"', 'data-zoom="fit"', 'aria-label="زوم این', 'aria-label="زوم اوت',
                        "data-zoom-level", "zoomviewer.js"):
            self.assertIn(control, html, control)
        self.assertIn("باز کردن تصویر کامل مدرک", html)  # تصویر کامل از خود مدرک باز می‌شود

    def test_region_editor_uses_the_full_image(self):
        html = self.page()
        editor = html[html.index("data-region-editor"):]
        self.assertIn('data-initial=', editor)
        self.assertIn(reverse("attachment_file", args=[self.case.pk, self.att.pk]), editor)
        self.assertIn("ناحیه پیش‌فرض است", html)  # تا وقتی دفتر تنظیم نکرده

    def test_after_saving_a_region_the_default_note_goes_away(self):
        docs.set_focus_region(self.resp, self.att, {"x": 0.3, "y": 0.1, "w": 0.6, "h": 0.5})
        self.assertNotIn("ناحیه پیش‌فرض است", self.page())

    def test_other_documents_keep_their_full_image_but_also_zoom(self):
        birth = docs.upload_document(self.resp, self.case.documents.get(item__code="birth_certificate"),
                                     SimpleUploadedFile("b.jpg", self.original))
        html = self.page(view=birth.pk)
        viewer = html[html.index("data-zoom-viewer"):html.index("</details>") if "region-editor" in html else None]
        self.assertIn(reverse("attachment_file", args=[self.case.pk, birth.pk]), viewer)
        self.assertNotIn("data-region-editor", html)  # ناحیه فقط برای صفحه مشخصات گذرنامه
        self.assertNotIn("فقط <strong>بلوک اطلاعات</strong>", html)
        self.assertIn('data-zoom="in"', html)


class ZoomScriptTests(SimpleTestCase):
    path = Path(__file__).resolve().parent.parent / "static" / "dastyar" / "zoomviewer.js"

    def test_script_exists_and_wires_zoom_in_out_fit_pan_and_region_editor(self):
        js = self.path.read_text()
        for hook in ("data-zoom-viewer", "data-region-editor", "'in'", "'out'", "wheel", "ctrlKey", "pointerdown",
                     "keydown", "MIN =", "MAX =", "toFixed(4)"):
            self.assertIn(hook, js, hook)

    def test_script_has_valid_syntax(self):
        try:
            result = subprocess.run(["node", "--check", str(self.path)], capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            self.skipTest("node در دسترس نیست")
        self.assertEqual(result.returncode, 0, result.stderr)
