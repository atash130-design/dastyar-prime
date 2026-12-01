"""
«چاپ فرم» و مقدار تأییدنشده (گزارش آزمون دفتر ۱ دسامبر ۲۰۲۶، موارد ۱، ۲ و ۳؛ جواب CTO دور ۱۵ مورد ۴۱).
همه داده‌ها ساختگی‌اند.
"""

import io
import shutil
import tempfile
from unittest import mock

import numpy as np
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from pypdf import PdfReader

from dastyar.cases import operations as cases
from dastyar.officialforms import pdf as pdfkit
from dastyar.passport_renewal import borders, form001, form001_ops as ops, form001_pdf as fp
from dastyar.passport_renewal.models import Form001Draft

from . import factories as f
from .test_form001 import complete_answers


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-print-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.col = f.colleague(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office), f.passport_service())
        self.client.force_login(self.resp.user)


class PrintButtonTests(Base):
    def test_the_profile_tab_has_a_print_item_that_opens_the_official_pdf(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        self.assertContains(page, 'id="f1-print"')
        self.assertContains(page, "چاپ فرم")
        r = self.client.get(reverse("form001_print", args=[self.case.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(r["Content-Disposition"].startswith("inline;"))
        self.assertEqual(len(PdfReader(io.BytesIO(r.content)).pages), 1)

    def test_it_is_the_same_function_that_builds_the_confirmed_version(self):
        ops.save_draft(self.resp, self.case, complete_answers())
        with mock.patch.object(fp, "build_pdf", wraps=fp.build_pdf) as spy:
            self.client.get(reverse("form001_print", args=[self.case.pk]))
        self.assertEqual(spy.call_count, 1)  # همان build_pdf که approve_version و پیش‌نمایش صدا می‌زنند

    def test_access_follows_the_case(self):
        url = reverse("form001_print", args=[self.case.pk])
        self.client.force_login(self.col.user)  # همکار محول‌نشده
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(f.responsible(f.office()).user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_print_is_logged(self):
        from dastyar.core.models import ActionLog
        self.client.get(reverse("form001_print", args=[self.case.pk]))
        self.assertTrue(ActionLog.objects.filter(action="form001.printed").exists())


class UnconfirmedBorderTests(Base):
    def test_accept_all_never_applies_the_default_border(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        self.assertIn("last_exit_border", ops.suggestions(self.resp, self.case))
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"all": "1"})
        self.assertEqual(Form001Draft.objects.get(case=self.case).last_exit_border, "")

    def test_the_owner_can_still_accept_it_explicitly_and_it_still_needs_a_separate_review(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"key": "last_exit_border"})
        draft = Form001Draft.objects.get(case=self.case)
        self.assertEqual(draft.last_exit_border, borders.DEFAULT)
        self.assertIn("last_exit_border", draft.needs_review)

    def test_a_value_awaiting_review_is_blank_in_preview_and_print_but_kept_in_the_draft(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        ops.accept_suggestions(self.resp, self.case, ["last_exit_border"])
        draft = Form001Draft.objects.get(case=self.case)
        snap = ops._printable_snapshot(draft)
        self.assertNotIn("last_exit_border", snap)
        self.assertNotIn("last_exit_border_printed", snap)
        self.assertEqual(draft.last_exit_border, borders.DEFAULT)  # در پیش‌نویس می‌ماند تا تأیید شود
        with mock.patch.object(fp, "build_pdf", wraps=fp.build_pdf) as spy:
            self.client.get(reverse("form001_print", args=[self.case.pk]))
            self.client.get(reverse("form001_preview", args=[self.case.pk]))
        for call in spy.call_args_list:
            self.assertNotIn("last_exit_border_printed", call.args[0])

    def test_after_the_separate_confirmation_it_is_printed(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        ops.accept_suggestions(self.resp, self.case, ["last_exit_border"])
        ops.confirm_review(self.resp, self.case, "last_exit_border")
        snap = ops._printable_snapshot(Form001Draft.objects.get(case=self.case))
        self.assertEqual(snap["last_exit_border_printed"], borders.DEFAULT)

    def test_the_form_page_shows_no_selected_border_before_the_owner_chooses(self):
        ops.save_draft(self.resp, self.case, complete_answers(last_exit_border=""))
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        self.assertNotContains(page, f'<option value="{borders.DEFAULT}" selected')


class FrameIntactTests(Base):
    """
    گزارش مورد ۲ (تأییدشده توسط CTO): لبه راست قاب در همه ردیف‌ها هم‌تراز است و چاپ هیچ خط دیگری از قاب را پاک یا
    بازنویسی نمی‌کند (حتی با نام‌های بلند و تصویر اقامت).
    """

    SCALE = 4
    EDGE_X = (593.0 * 4, 595.0 * 4)  # تنها جایی که عمداً تغییر می‌کند

    def render(self, values, image=None):
        png = pdfkit.render_png(fp.build_pdf(values, image, "full"), width=612 * self.SCALE)
        return np.array(Image.open(io.BytesIO(png)).convert("L"))

    def template(self):
        tpl = pdfkit.render_png(open(fp.TEMPLATE_PATH, "rb").read(), width=612 * self.SCALE)
        return np.array(Image.open(io.BytesIO(tpl)).convert("L"))

    def test_no_dark_template_pixel_is_erased_or_covered_except_the_right_edge_alignment(self):
        from .test_form001_pdf import real_jpeg

        tpl = self.template()
        for overrides in ({}, {"first_name": "محمدمهدی", "last_name": "استادمیرزا کاشانی",
                              "first_en": "MOHAMMADMEHDI", "last_en": "OSTADMIRZAKASHANI"}):
            out = self.render(complete_answers(**overrides), real_jpeg())
            changed = (tpl < 110) & (out > 135)
            changed[:, int(self.EDGE_X[0]):int(self.EDGE_X[1])] = False
            self.assertEqual(int(changed.sum()), 0, overrides)

    def test_the_right_border_is_one_straight_line_in_every_row(self):
        """قالب خام در بالای ردیف جنسیت پله دارد (ستون ۲۳۷۴ بالا و ۲۳۷۶ پایین، در رندر ۴ برابر)؛ خروجی ما نه."""
        tpl_dark = self.template() < 140
        self.assertEqual([x for x in range(2300, 2448) if tpl_dark[700:760, x].sum() > 54], [2374])  # قالب خام
        self.assertEqual([x for x in range(2300, 2448) if tpl_dark[2000:2100, x].sum() > 90], [2376])
        out_dark = self.render(complete_answers()) < 140
        for y0, y1 in ((700, 760), (900, 1000), (1150, 1200), (1300, 1400), (2000, 2100), (2800, 2900)):
            cols = [x for x in range(2300, 2448) if out_dark[y0:y1, x].sum() > (y1 - y0) * 0.9]
            self.assertEqual(cols, [2376], (y0, y1))

    def test_the_template_file_and_its_fingerprint_are_untouched(self):
        import hashlib
        self.assertEqual(hashlib.sha256(open(fp.TEMPLATE_PATH, "rb").read()).hexdigest(), fp.TEMPLATE_SHA256)
