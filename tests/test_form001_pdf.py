"""
آزمون‌های قدم ۶ — PDF و چاپ فرم ۰۰۱: A12 (PDF و چاپ رسمی) و بخش‌هایی از A11.
همه داده‌ها و تصویرها ساختگی‌اند.
"""

import io
import shutil
import tempfile
from unittest import mock

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.officialforms import pdf as pdfkit
from dastyar.officialforms.models import FormVersion
from dastyar.passport_renewal import form001, form001_ops as ops, form001_pdf as fp

from . import factories as f
from .test_form001 import complete_answers

SCALE = 4


def real_jpeg(color=(120, 170, 140), size=(600, 400), split=False):
    im = Image.new("RGB", size, color)
    if split:  # نیمه بالا و پایین متفاوت
        for x in range(size[0]):
            for y in range(size[1] // 2, size[1]):
                im.putpixel((x, y), (200, 40, 40))
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def tiny_pdf():
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(100, 750, "RESIDENCE TEST PDF")
    c.save()
    return buf.getvalue()


def gray(values, image=None, crop="full"):
    png = pdfkit.render_png(fp.build_pdf(values, image, crop), width=612 * SCALE)
    return Image.open(io.BytesIO(png)).convert("L")


def ink(im, x0, y0, x1, y1):
    """تعداد پیکسل‌های تیره در ناحیه (مختصات pt، y از پایین)."""
    box = (int(x0 * SCALE), int((792 - y1) * SCALE), int(x1 * SCALE), int((792 - y0) * SCALE))
    region = im.crop(box)
    return sum(1 for p in region.getdata() if p < 110)


def region_bytes(im, x0, y0, x1, y1):
    """خود پیکسل‌های ناحیه؛ برای مقایسه وقتی شمارش پیکسل تیره کافی نیست."""
    return im.crop((int(x0 * SCALE), int((792 - y1) * SCALE), int(x1 * SCALE), int((792 - y0) * SCALE))).tobytes()


def tick_region(pos):
    x, y = pos
    return (x, y, x + fp.TICK_SIZE, y + fp.TICK_SIZE)


class PdfBase(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-pdf-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office), f.passport_service())
        self.blank = gray({})

    def fill(self, **overrides):
        return ops.save_draft(self.resp, self.case, complete_answers(**overrides))

    def values(self, **overrides):
        data = complete_answers(**overrides)
        return {k: form001.normalize(k, v) for k, v in data.items()}


class A12OfficialOutputTests(PdfBase):
    def test_letter_size_single_page_and_no_print_scaling(self):
        data = fp.build_pdf(self.values())
        reader = PdfReader(io.BytesIO(data))
        self.assertEqual(len(reader.pages), 1)
        box = reader.pages[0].mediabox
        self.assertEqual((float(box.width), float(box.height)), (612.0, 792.0))
        prefs = reader.trailer["/Root"]["/ViewerPreferences"]
        self.assertEqual(prefs["/PrintScaling"], "/None")

    def test_official_template_is_the_approved_file(self):
        from pathlib import Path

        self.assertEqual(pdfkit.file_sha256(fp.TEMPLATE_PATH), fp.TEMPLATE_SHA256)
        self.assertEqual(pdfkit.file_sha256(Path("reference/old-app/form001.pdf")), fp.TEMPLATE_SHA256)

    def test_no_pdf_without_official_template(self):
        with mock.patch.object(fp, "TEMPLATE_SHA256", "0" * 64):
            with self.assertRaises(ValidationError) as ctx:
                fp.build_pdf(self.values())
        self.assertIn("قالب رسمی", " ".join(ctx.exception.messages))
        with mock.patch.object(fp, "TEMPLATE_PATH", fp.TEMPLATE_PATH.with_name("missing.pdf")):
            with self.assertRaises(ValidationError):
                fp.build_pdf(self.values())

    def test_latin_names_letter_by_letter_uppercase(self):
        # حرف اول «T» در اولین مربع ردیف نام: جوهر دارد؛ مربع بیستم خالی است
        im = gray(self.values(first_en="testname"))
        row = fp.LATIN_BOXES["first_en"]

        def box(i):
            cx = row["centers"][i]
            return (cx - 5.5, row["bottom"] + 2, cx + 5.5, row["top"] - 2)

        self.assertGreater(ink(im, *box(0)) - ink(self.blank, *box(0)), 15)
        self.assertEqual(ink(im, *box(19)), ink(self.blank, *box(19)))

    def test_national_id_digit_by_digit(self):
        im = gray(self.values())
        for left in fp.NID_SEGMENTS:
            region = (left, fp.NID_BASELINE, left + fp.NID_SEG_W, fp.NID_BASELINE + 9)
            self.assertGreater(ink(im, *region), ink(self.blank, *region) + 10, left)

    def test_ticks_only_from_explicit_answers(self):
        base = self.values(gender="", residence_type="", education="", foreign_citizen="", asylum="", military="")
        empty = gray(base)
        for pos in list(fp.GENDER_TICKS.values()) + list(fp.RESIDENCE_TICKS.values()) + list(fp.EDUCATION_TICKS.values()) + list(fp.MILITARY_TICKS.values()):
            self.assertEqual(ink(empty, *tick_region(pos)), ink(self.blank, *tick_region(pos)), pos)
        for pos in (fp.FOREIGN["tick"], fp.ASYLUM["tick"]):
            region = (pos[0], pos[1], pos[0] + fp.TICK_BIG, pos[1] + fp.TICK_BIG)
            self.assertEqual(ink(empty, *region), ink(self.blank, *region))

    def test_each_choice_ticks_only_its_own_box(self):
        cases_ = [
            ("gender", "مرد", fp.GENDER_TICKS, {"gender": "زن"}),
            ("residence_type", "ویزای J-1", fp.RESIDENCE_TICKS, {}),
            ("education", "دکتری", fp.EDUCATION_TICKS, {}),
        ]
        for field, value, table, extra in cases_:
            im = gray(self.values(**{field: value}))
            target = {k.value if hasattr(k, "value") else k: v for k, v in table.items()}[value]
            for pos in table.values():
                has_more = ink(im, *tick_region(pos)) > ink(gray(self.values(**{field: ""})), *tick_region(pos)) + 8
                self.assertEqual(has_more, pos == target, (field, value, pos))

    def test_associate_degree_has_no_tick(self):
        im = gray(self.values(education="فوق دیپلم"))
        none = gray(self.values(education=""))
        for pos in fp.EDUCATION_TICKS.values():
            self.assertEqual(ink(im, *tick_region(pos)), ink(none, *tick_region(pos)))

    def test_military_only_ticked_for_men(self):
        woman = gray(self.values(gender="زن", military="مشمول غایب"))
        no_mil = gray(self.values(gender="زن", military=""))
        for pos in fp.MILITARY_TICKS.values():
            self.assertEqual(ink(woman, *tick_region(pos)), ink(no_mil, *tick_region(pos)))
        man = gray(self.values(gender="مرد", military="مشمول غایب"))
        pos = fp.MILITARY_TICKS["مشمول غایب"]
        self.assertGreater(ink(man, *tick_region(pos)), ink(no_mil, *tick_region(pos)) + 8)

    def test_foreign_citizenship_and_asylum_tick_and_name(self):
        im = gray(self.values(foreign_citizen="بله", asylum="بله", asylum_reason="دلیل آزمایشی"))
        for pos in (fp.FOREIGN["tick"], fp.ASYLUM["tick"]):
            region = (pos[0], pos[1], pos[0] + fp.TICK_BIG, pos[1] + fp.TICK_BIG)
            self.assertGreater(ink(im, *region), ink(self.blank, *region) + 15)
        # نام متقاضی روی خط نقطه‌چین مقابل «اینجانب»
        r = (fp.FOREIGN["name_left"], fp.FOREIGN["baseline"] - 2, fp.FOREIGN["name_right"], fp.FOREIGN["baseline"] + 9)
        self.assertGreater(ink(im, *r), ink(self.blank, *r) + 30)

    def test_signature_area_stays_empty(self):
        im = gray(self.values(form_date=""))
        region = (174.4, 25.0, 284.0, 45.0)  # فقط خط امضا
        self.assertEqual(ink(im, *region), ink(self.blank, *region))

    def test_name_printed_in_front_of_ejanab_at_the_bottom(self):
        box = fp.DECLARATION_NAME
        region = (box["left"], box["baseline"] - 3, box["right"], box["baseline"] + 9)
        im = gray(self.values())
        self.assertGreater(ink(im, *region), ink(self.blank, *region) + 40)
        # بدون هیچ نامی چیزی چاپ نمی‌شود
        empty = gray({})
        self.assertEqual(ink(empty, *region), ink(self.blank, *region))

    def test_ejanab_places_never_use_the_latin_name(self):
        """docs/cto-answers-8.md: در هر سه جای «اینجانب» نام فارسی؛ نام لاتین فقط در خانه‌های لاتین بالا."""
        box = fp.DECLARATION_NAME
        declaration = (box["left"], box["baseline"] - 3, box["right"], box["baseline"] + 9)
        sections = [
            (s["name_left"], s["baseline"] - 2, s["name_right"], s["baseline"] + 9) for s in (fp.FOREIGN, fp.ASYLUM)
        ]
        # نام فارسی نیست ولی نام لاتین هست: هر سه جا خالی می‌مانند (جایگزین لاتین نمی‌شود)
        latin_only = gray(self.values(first_name="", last_name="", foreign_citizen="بله", asylum="بله",
                                      asylum_reason="دلیل"))
        for region in [declaration] + sections:
            self.assertEqual(ink(latin_only, *region), ink(self.blank, *region), region)
        # نام لاتین همچنان در خانه‌های بالا چاپ می‌شود
        row = fp.LATIN_BOXES["first_en"]
        first_box = (row["centers"][0] - 5.5, row["bottom"] + 2, row["centers"][0] + 5.5, row["top"] - 2)
        self.assertGreater(ink(latin_only, *first_box), ink(self.blank, *first_box) + 15)
        # با نام فارسی هر سه جا نام دارند
        persian = gray(self.values(foreign_citizen="بله", asylum="بله", asylum_reason="دلیل"))
        for region in [declaration] + sections:
            self.assertGreater(ink(persian, *region), ink(self.blank, *region) + 30, region)

    def test_persian_names_in_ejanab_places_are_the_same_text_as_the_persian_name_fields(self):
        values = self.values(first_name="علی‌رضا", last_name="میرزایی راد")
        self.assertEqual(fp._persian_name(values), "علی‌رضا میرزایی راد")
        self.assertEqual(fp._persian_name({"first_en": "ALI", "last_en": "RAD"}), "")

    def test_ejanab_rule_in_the_two_middle_right_sections(self):
        """docs/cto-answers-7.md: تیک و نام فقط با «بله»؛ وگرنه هر دو بخش خالی. خط اظهار پایین همیشه نام دارد."""

        def regions(section):
            name = (section["name_left"], section["baseline"] - 2, section["name_right"], section["baseline"] + 9)
            tick = (section["tick"][0], section["tick"][1], section["tick"][0] + fp.TICK_BIG, section["tick"][1] + fp.TICK_BIG)
            return name, tick

        reason = (fp.ASYLUM_REASON["left"], fp.ASYLUM_REASON["top_baseline"] - 12,
                  fp.ASYLUM_REASON["right"], fp.ASYLUM_REASON["top_baseline"] + 8)
        decl = fp.DECLARATION_NAME
        declaration = (decl["left"], decl["baseline"] - 3, decl["right"], decl["baseline"] + 9)
        signature = (174.4, 25.0, 284.0, 45.0)
        for foreign, asylum in (("خیر", "خیر"), ("", ""), ("بله", "خیر"), ("خیر", "بله"), ("بله", "بله")):
            im = gray(self.values(foreign_citizen=foreign, asylum=asylum,
                                  asylum_reason="دلیل آزمایشی" if asylum == "بله" else ""))
            for label, section, answer in (("foreign", fp.FOREIGN, foreign), ("asylum", fp.ASYLUM, asylum)):
                name_r, tick_r = regions(section)
                has_name = ink(im, *name_r) > ink(self.blank, *name_r) + 30
                has_tick = ink(im, *tick_r) > ink(self.blank, *tick_r) + 15
                self.assertEqual(has_name, answer == "بله", (label, foreign, asylum, "name"))
                self.assertEqual(has_tick, answer == "بله", (label, foreign, asylum, "tick"))
            self.assertEqual(ink(im, *reason) > ink(self.blank, *reason) + 20, asylum == "بله", "reason")
            # خط اظهار پایین: همیشه نام و نام خانوادگی؛ جای امضا همیشه خالی
            self.assertGreater(ink(im, *declaration), ink(self.blank, *declaration) + 40, (foreign, asylum))
            self.assertEqual(ink(im, *signature), ink(self.blank, *signature), (foreign, asylum))

    def test_declaration_name_condenses_instead_of_blocking_the_form(self):
        box = fp.DECLARATION_NAME
        region = (box["left"], box["baseline"] - 3, box["right"], box["baseline"] + 9)
        # نام فارسی بلند: روی نقطه‌چین کوتاه «اینجانب» کوچک‌تر و باریک‌تر نوشته می‌شود، فرم رد نمی‌شود
        for first, last in (("محمدحسین", "عبدالرحمن‌زاده خلیل‌آبادی"), ("سیدمحمدعلی‌اصغر", "عبدالرحمن‌زاده خلیل‌آبادی‌نژاد")):
            im = gray(self.values(first_name=first, last_name=last))
            self.assertGreater(ink(im, *region), ink(self.blank, *region) + 40, (first, last))
            # از نقطه‌چین بیرون نمی‌زند (سمت چپ نقطه‌چین، جلوی «صحت کلیه …»)
            self.assertEqual(ink(im, 296.0, 44.0, 301.0, 60.0), ink(self.blank, 296.0, 44.0, 301.0, 60.0))
        # بسیار بلند: دیگر خوانا نیست؛ پیام روشن، نه بریدن بی‌صدا
        with self.assertRaises(ValidationError) as ctx:
            # هر کدام در سلول خودشان جا می‌شوند ولی مجموع روی نقطه‌چین ۷۷ نقطه‌ای «اینجانب» خوانا نمی‌ماند
            fp.build_pdf(self.values(first_name="محمد " * 6, last_name="حسین " * 6))
        self.assertIn("اینجانب", " ".join(ctx.exception.messages))

    def test_persian_names_sit_on_the_line_of_their_label(self):
        im = gray(self.values())
        for key, box in fp.FA_ROWS.items():
            on_label = (box["left"], box["baseline"] - 2, box["right"], box["baseline"] + 10)
            below = (box["left"], box["baseline"] - 16, box["right"], box["baseline"] - 8)
            self.assertGreater(ink(im, *on_label), ink(self.blank, *on_label) + 40, key)
            self.assertEqual(ink(im, *below), ink(self.blank, *below), key)

    def test_birth_date_replaces_grey_hint(self):
        im = gray(self.values())
        region = (38.0, 459.0, 106.0, 474.0)
        self.assertGreater(ink(im, *region), ink(self.blank, *region) + 40)

    def test_latin_name_up_to_20_letters_unchanged(self):
        for key, row in fp.LATIN_BOXES.items():
            centers, size = fp.latin_layout(key, "A" * 20, "x")
            self.assertEqual(size, 12.0)
            self.assertEqual(tuple(centers), row["centers"])  # هر حرف وسط مربع اندازه‌گیری‌شده خودش

    def test_long_latin_name_is_written_closer_together_to_fit(self):
        name = "ABCDEFGHIJKLMNOPQRSTUVWXYZABCD"  # ۳۰ حرف
        row = fp.LATIN_BOXES["first_en"]
        centers, size = fp.latin_layout("first_en", name, "x")
        gaps = [b - a for a, b in zip(centers, centers[1:])]
        self.assertLess(max(gaps), min(b - a for a, b in zip(row["centers"], row["centers"][1:])))  # نزدیک‌تر
        self.assertAlmostEqual(centers[0], row["centers"][0])
        self.assertAlmostEqual(centers[-1], row["centers"][-1])  # از ردیف بیرون نمی‌زند
        im = gray(self.values(first_en=name))
        for cx in (row["centers"][0], row["centers"][-1]):  # هم اولین و هم آخرین مربع جوهر دارند
            region = (cx - 5.5, row["bottom"] + 2, cx + 5.5, row["top"] - 2)
            self.assertGreater(ink(im, *region), ink(self.blank, *region) + 10, cx)
        left_out = (row["centers"][0] - 22.0, row["bottom"] + 2, row["centers"][0] - 8.0, row["top"] - 2)
        right_out = (row["centers"][-1] + 8.0, row["bottom"] + 2, row["centers"][-1] + 9.0, row["top"] - 2)
        for region in (left_out, right_out):  # بیرون ردیف
            self.assertEqual(ink(im, *region), ink(self.blank, *region))

    def test_widest_letters_do_not_overlap_when_compressed(self):
        from reportlab.pdfbase.pdfmetrics import stringWidth

        centers, size = fp.latin_layout("first_en", "W" * 40, "x")
        pitch = centers[1] - centers[0]
        self.assertLessEqual(stringWidth("W", "Helvetica-Bold", size), pitch)
        self.assertGreaterEqual(size, 6.0)

    def test_long_latin_names_accepted_by_the_form_until_the_readable_limit(self):
        _, errors = self.fill(first_en="A" * 30)
        self.assertNotIn("first_en", errors)
        self.assertTrue(self.st()["ready"])
        fp.build_pdf(self.values(first_en="B" * 45, last_en="C" * 45, father_en="D" * 45))
        _, errors = self.fill(first_en="A" * 46)
        self.assertIn("first_en", errors)
        with self.assertRaises(ValidationError):
            fp.build_pdf(self.values(first_en="A" * 46))
        self.assertFalse(self.st()["ready"])

    def test_overlong_text_raises_clear_error(self):
        with self.assertRaises(ValidationError):
            fp.build_pdf(self.values(address="X" * 400))
        with self.assertRaises(ValidationError):
            fp.build_pdf(self.values(asylum="بله", asylum_reason="کلمه " * 300))

    def st(self):
        return ops.status(self.case, ops.get_draft(self.resp, self.case))


class FrameImageTests(PdfBase):
    FRAME = fp.IMAGE_FRAME

    def test_image_fills_frame_and_crop_options_differ(self):
        jpeg = real_jpeg(split=True)
        full = gray(self.values(), jpeg, "full")
        top = gray(self.values(), jpeg, "top")
        bottom = gray(self.values(), jpeg, "bottom")
        self.assertNotEqual(full.tobytes(), top.tobytes())
        self.assertNotEqual(top.tobytes(), bottom.tobytes())
        x0, y0, x1, y1 = self.FRAME
        self.assertNotEqual(region_bytes(full, x0, y0, x1, y1), region_bytes(self.blank, x0, y0, x1, y1))

    def test_empty_frame_keeps_official_placeholder(self):
        im = gray(self.values())
        x0, y0, x1, y1 = self.FRAME
        self.assertEqual(region_bytes(im, x0, y0, x1, y1), region_bytes(self.blank, x0, y0, x1, y1))

    def test_corrupt_image_gives_clear_error(self):
        with self.assertRaises(ValidationError):
            fp.build_pdf(self.values(), b"not an image", "full")

    def test_residence_pdf_document_can_be_used_as_image(self):
        doc = self.case.documents.get(item__code="residence")
        a = docs.upload_document(self.resp, doc, SimpleUploadedFile("res.pdf", tiny_pdf()))
        self.fill(residence_type="کارت اقامت دائم", residence_basis="اشتغال")
        ops.set_residence_image(self.resp, self.case, a)
        png = ops.preview_png(self.resp, self.case)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertTrue(ops.status(self.case, ops.get_draft(self.resp, self.case))["ready"])

    def test_jpeg_residence_in_version_pdf_and_crop_saved(self):
        doc = self.case.documents.get(item__code="residence")
        a = docs.upload_document(self.resp, doc, SimpleUploadedFile("res.jpg", real_jpeg(split=True)))
        self.fill(residence_type="کارت اقامت دائم", residence_basis="اشتغال")
        ops.set_residence_image(self.resp, self.case, a, crop="top")
        version = ops.approve_version(self.resp, self.case)
        self.assertEqual(version.data["residence_image_crop"], "top")
        with version.pdf_file.open("rb") as fh:
            stored = Image.open(io.BytesIO(pdfkit.render_png(fh.read(), width=612 * SCALE))).convert("L")
        x0, y0, x1, y1 = self.FRAME
        self.assertNotEqual(region_bytes(stored, x0, y0, x1, y1), region_bytes(self.blank, x0, y0, x1, y1))

    def test_invalid_crop_rejected(self):
        with self.assertRaises(ValidationError):
            ops.set_residence_image(self.resp, self.case, None, omitted=True, crop="left")


class VersionPdfTests(PdfBase):
    def test_version_stores_pdf_with_hashes_and_filename(self):
        self.fill()
        v = ops.approve_version(self.resp, self.case)
        self.assertTrue(v.pdf_file.name.endswith(".pdf"))
        with v.pdf_file.open("rb") as fh:
            data = fh.read()
        import hashlib

        self.assertEqual(hashlib.sha256(data).hexdigest(), v.pdf_sha256)
        self.assertEqual(v.template_sha256, fp.TEMPLATE_SHA256)
        self.assertEqual(fp.output_filename(v.data), "فرم 001 - نام‌آزمایشی خانوادگی‌آزمایشی.pdf")

    def test_filename_uses_latin_when_no_persian_and_strips_bad_characters(self):
        self.assertEqual(fp.output_filename({"first_en": "ANN", "last_en": "LEE"}), "فرم 001 - Ann Lee.pdf")
        self.assertEqual(fp.output_filename({"first_name": 'a/b:c', "last_name": "d*e"}), "فرم 001 - a b c d e.pdf")

    def test_old_pdf_does_not_change_when_template_changes(self):
        self.fill()
        v1 = ops.approve_version(self.resp, self.case)
        with v1.pdf_file.open("rb") as fh:
            before = fh.read()
        with mock.patch.object(fp, "TEMPLATE_SHA256", "f" * 64):
            with self.assertRaises(ValidationError):
                ops.approve_version(self.resp, self.case)
        self.assertEqual(FormVersion.objects.count(), 1)  # نسخه ناقص ساخته نشد
        v1.refresh_from_db()
        with v1.pdf_file.open("rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_preview_and_saved_pdf_are_the_same_output(self):
        self.fill()
        preview = ops.preview_png(self.resp, self.case, width=900)
        v = ops.approve_version(self.resp, self.case)
        with v.pdf_file.open("rb") as fh:
            printed = pdfkit.render_png(fh.read(), width=900)
        self.assertEqual(preview, printed)

    def test_correction_creates_new_pdf_old_one_kept(self):
        self.fill()
        v1 = ops.approve_version(self.resp, self.case)
        ops.save_draft(self.resp, self.case, {"city": "Ottawa"})
        v2 = ops.approve_version(self.resp, self.case)
        self.assertNotEqual(v1.pdf_sha256, v2.pdf_sha256)
        self.assertNotEqual(v1.pdf_file.name, v2.pdf_file.name)

    def test_draft_preview_works_for_incomplete_form(self):
        ops.save_draft(self.resp, self.case, {"first_en": "ALI"})
        self.assertTrue(ops.preview_png(self.resp, self.case).startswith(b"\x89PNG"))


class PdfHttpTests(PdfBase):
    def setUp(self):
        super().setUp()
        self.fill()
        self.version = ops.approve_version(self.resp, self.case)
        self.pdf_url = reverse("form001_version_pdf", args=[self.case.pk, 1])
        self.png_url = reverse("form001_version_preview", args=[self.case.pk, 1])
        self.draft_url = reverse("form001_preview", args=[self.case.pk])

    def test_download_headers_and_content(self):
        self.client.force_login(self.resp.user)
        r = self.client.get(self.pdf_url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r["Content-Disposition"].startswith("attachment;"))
        self.assertIn(
            "filename*=UTF-8''%D9%81%D8%B1%D9%85%20001%20-%20", r["Content-Disposition"]
        )
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertTrue(self.client.get(self.pdf_url + "?inline=1")["Content-Disposition"].startswith("inline;"))

    def test_png_endpoints(self):
        self.client.force_login(self.resp.user)
        for url in (self.png_url, self.draft_url):
            r = self.client.get(url)
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.client.get(reverse("form001_version_pdf", args=[self.case.pk, 9])).status_code, 404)

    def test_other_office_and_unassigned_colleague_get_404(self):
        outsider = f.responsible(f.office())
        col = f.colleague(self.office)
        for who in (outsider, col):
            self.client.force_login(who.user)
            for url in (self.pdf_url, self.png_url, self.draft_url):
                self.assertEqual(self.client.get(url).status_code, 404, (who.role, url))
        cases.assign_case(self.resp, self.case, col)
        self.assertEqual(self.client.get(self.pdf_url).status_code, 200)

    def test_anonymous_redirected(self):
        for url in (self.pdf_url, self.png_url, self.draft_url):
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_preview_error_is_plain_text_not_blank_page(self):
        self.client.force_login(self.resp.user)
        with mock.patch.object(fp, "TEMPLATE_SHA256", "0" * 64):
            r = self.client.get(self.draft_url)
        self.assertEqual(r.status_code, 422)
        self.assertIn("قالب رسمی", r.content.decode())

    def test_form_tab_shows_preview_and_pdf_links(self):
        self.client.force_login(self.resp.user)
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        self.assertContains(page, "پیش‌نمایش رسمی")
        self.assertContains(page, "دانلود PDF برای چاپ")
        self.assertContains(page, self.pdf_url)

    def test_approve_over_http_blocked_when_template_invalid(self):
        self.client.force_login(self.resp.user)
        ops.save_draft(self.resp, self.case, {"city": "Ottawa"})
        with mock.patch.object(fp, "TEMPLATE_SHA256", "0" * 64):
            r = self.client.post(reverse("form001_approve", args=[self.case.pk]), follow=True)
        self.assertContains(r, "قالب رسمی")
        self.assertEqual(FormVersion.objects.count(), 1)
