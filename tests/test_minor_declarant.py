"""Form 001 declaration flow; all examples are synthetic."""
from datetime import date
from unittest.mock import patch

from django.urls import reverse

from dastyar.core import jalali
from dastyar.officialforms.models import FormVersion
from dastyar.passport_renewal import form001
from dastyar.passport_renewal import form001_ops as ops

from .test_form001 import Base as Form001TestBase, complete_answers

BIRTH = "%04d/%02d/%02d" % jalali.gregorian_to_jalali(2008, 12, 14)
PARENT = "والد آزمایشی"


class MinorDeclarantTests(Form001TestBase):
    def test_minor_asks_for_parent_and_approval_uses_parent_only_in_declaration(self):
        profile = reverse("case_detail", args=[self.case.pk]) + "?tab=profile"
        save = reverse("form001_save", args=[self.case.pk])
        approve = reverse("form001_approve", args=[self.case.pk])
        self.client.force_login(self.resp.user)
        with patch.object(form001.timezone, "localdate", return_value=date(2026, 12, 13)):
            self.assertEqual(self.client.post(save, complete_answers(
                birth_date=BIRTH, last_exit_date="1404/05/15")).status_code, 302)
            html = self.client.get(profile).content.decode()
            self.assertRegex(html, r'data-field="parent_declarant_name"\s+class=')
            self.assertIn("parent_declarant_name", self.st()["missing"])
            self.assertEqual(ops.snapshot(ops.get_draft(self.resp, self.case))["bottom_declaration_name"], "")
            self.client.post(approve)
            self.assertFalse(FormVersion.objects.filter(case=self.case).exists())
            self.client.post(save, {"parent_declarant_name": PARENT})
            self.client.post(approve)
            version = FormVersion.objects.get(case=self.case)
            self.assertEqual(version.data["bottom_declaration_name"], PARENT)
            self.assertEqual(version.data["father"], "پدرآزمایشی")
            self.assertEqual(version.data["first_name"], "نام‌آزمایشی")
            self.assertTrue(version.pdf_sha256)
        with patch.object(form001.timezone, "localdate", return_value=date(2026, 12, 14)):
            snap = ops.snapshot(ops.get_draft(self.resp, self.case))
            self.assertNotIn("parent_declarant_name", snap)
            self.assertNotIn("bottom_declaration_name", snap)
        version.refresh_from_db()
        self.assertEqual(version.data["bottom_declaration_name"], PARENT)

    def test_unknown_invalid_or_future_birth_does_not_choose_declarant(self):
        with patch.object(form001.timezone, "localdate", return_value=date(2026, 12, 13)):
            for birth in ("", "1365/13/20", "1450/01/01"):
                with self.subTest(birth=birth):
                    draft, _ = self.fill(birth_date=birth, parent_declarant_name=PARENT)
                    state = self.st()
                    self.assertFalse(state["ready"])
                    self.assertEqual(ops.snapshot(draft)["bottom_declaration_name"], "")
                    self.assertIsNone(form001.is_minor({"birth_date": birth}))
