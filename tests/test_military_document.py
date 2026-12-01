"""
مدرک پایان خدمت / معافیت دائم: اختیاری و فقط برای آقایان (جواب CTO، گزارش آزمون دفتر ۱ دسامبر ۲۰۲۶، مورد ۵).
"""

import shutil
import tempfile

from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentTemplate
from dastyar.passport_renewal.definition import MILITARY_CODE
from dastyar.passport_renewal.models import Form001Draft

from . import factories as f
from .test_info_block import jpeg, passport_image


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-mil-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office), f.passport_service())
        self.client.force_login(self.resp.user)

    def codes(self):
        return [d.item.code for d in docs.case_documents(self.resp, self.case)]


class MilitaryDocumentTests(Base):
    def test_it_is_the_eighth_optional_item_of_the_suggested_template(self):
        template = DocumentTemplate.objects.get(office=self.office, is_current=True)
        items = list(template.items.order_by("order"))
        self.assertEqual(len(items), 8)
        self.assertEqual((items[-1].code, items[-1].is_required), (MILITARY_CODE, False))

    def test_visible_for_men_and_while_gender_is_unknown(self):
        self.assertIn(MILITARY_CODE, self.codes())
        Form001Draft.objects.update_or_create(case=self.case, defaults={"gender": "مرد"})
        self.assertIn(MILITARY_CODE, self.codes())

    def test_hidden_for_women_everywhere_and_uploads_are_refused(self):
        Form001Draft.objects.update_or_create(case=self.case, defaults={"gender": "زن"})
        self.assertNotIn(MILITARY_CODE, self.codes())
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=documents")
        self.assertNotContains(page, "مدرک پایان خدمت")
        cd = self.case.documents.get(item__code=MILITARY_CODE)
        with self.assertRaises(PermissionDenied):
            docs.upload_document(self.resp, cd, SimpleUploadedFile("m.jpg", jpeg(passport_image())))

    def test_it_never_counts_as_a_missing_required_document(self):
        self.assertFalse([m for m in docs.completion(self.case)["missing"] if "پایان خدمت" in m])
        self.assertEqual(docs.completion(self.case)["total_required"], 4)

    def test_men_can_upload_it_and_it_appears_in_the_documents_tab(self):
        Form001Draft.objects.update_or_create(case=self.case, defaults={"gender": "مرد"})
        cd = self.case.documents.get(item__code=MILITARY_CODE)
        docs.upload_document(self.resp, cd, SimpleUploadedFile("m.jpg", jpeg(passport_image())))
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=documents")
        self.assertContains(page, "مدرک پایان خدمت")


class MigrationTests(Base):
    def test_existing_offices_get_a_new_template_version_and_old_cases_keep_theirs(self):
        import importlib

        from django.apps import apps

        service = f.passport_service()
        seven = [i for i in service.definition.suggested_documents if i["code"] != MILITARY_CODE]
        o = f.office(publish_template=False)
        mgr = f.manager(o)
        docs.publish_template(mgr, service, seven, reason="نسخه قدیمی بدون مدرک هشتم")
        old_case, _ = cases.open_case(f.responsible(o), f.customer(o), service)
        self.assertEqual(old_case.documents.count(), 7)
        mod = importlib.import_module("dastyar.documents.migrations.0005_military_document")
        mod.add_military_item(apps, None)
        current = docs.current_template(o, service)
        self.assertEqual((current.version, current.items.count()), (2, 8))
        self.assertEqual(current.items.order_by("order").last().code, MILITARY_CODE)
        old_case.refresh_from_db()
        self.assertEqual(old_case.documents.count(), 7)  # پرونده قدیمی دست‌نخورده
        self.assertEqual(old_case.document_template.template.version, 1)
        mod.add_military_item(apps, None)  # دوباره اجرا نسخه تازه نمی‌سازد
        self.assertEqual(docs.current_template(o, service).version, 2)
