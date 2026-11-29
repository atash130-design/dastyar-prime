"""
آزمون‌های قدم ۲ (مدارک): A05، A06، A07، A08 و بخش مدارک A01، A02.
فایل‌ها ساختگی‌اند و فقط سرآیند نوع فایل را دارند.
"""

import shutil
import tempfile

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from dastyar.cases import operations as cases
from dastyar.documents import files
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentStatus, StoredFile

from . import factories as f

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"\x00" * 64
HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64


def upload(content=JPEG, name="WhatsApp Image 2026-11-01.jpeg"):
    return SimpleUploadedFile(name, content)


class _MediaMixin:
    def setUp(self):
        self._media = tempfile.mkdtemp(prefix="dastyar-test-media-")
        self._override = override_settings(PRIVATE_MEDIA_ROOT=self._media)
        self._override.enable()
        self.addCleanup(self._override.disable)
        self.addCleanup(shutil.rmtree, self._media, ignore_errors=True)
        super().setUp()

    def open_case(self, office=None):
        office = office or f.office()
        resp = f.responsible(office)
        case, _ = cases.open_case(resp, f.customer(office), f.passport_service())
        return case, resp

    def doc(self, case, code):
        return case.documents.get(item__code=code)


class TemplateTests(_MediaMixin, TestCase):
    def test_case_gets_template_of_final_list_in_order(self):
        case, _ = self.open_case()
        titles = [d.item.code for d in case.documents.all()]
        self.assertEqual(
            titles,
            ["passport_bio_page", "birth_certificate", "residence", "photo_2x2",
             "exit_stamp_page", "national_card", "photo_id"],
        )
        self.assertEqual(case.document_template.template.version, 1)

    def test_case_cannot_open_without_template(self):
        o = f.office(publish_template=False)
        with self.assertRaises(ValidationError):
            cases.open_case(f.responsible(o), f.customer(o), f.passport_service())
        self.assertFalse(o.cases.exists())

    def test_A05_new_version_does_not_change_old_cases(self):
        o = f.office()
        old_case, resp = self.open_case(o)
        items = list(f.passport_service().definition.suggested_documents) + [
            {"code": "extra_doc", "title": "مدرک فرضی D", "required": True, "multi_page": False}
        ]
        v2 = docs.publish_template(f.manager(o), f.passport_service(), items, reason="آزمون")
        self.assertEqual(v2.version, 2)
        new_case, _ = cases.open_case(resp, f.customer(o), f.passport_service())
        self.assertEqual(old_case.documents.count(), 7)
        self.assertEqual(new_case.documents.count(), 8)
        self.assertEqual(docs.completion(old_case)["total_required"], 4)

    def test_templates_are_independent_per_office(self):
        o1, o2 = f.office(), f.office()
        items = [i for i in f.passport_service().definition.suggested_documents if i["required"]]
        docs.publish_template(f.manager(o1), f.passport_service(), items)
        self.assertEqual(docs.current_template(o1, f.passport_service()).items.count(), 4)
        self.assertEqual(docs.current_template(o2, f.passport_service()).items.count(), 7)

    def test_protected_documents_cannot_become_optional_or_removed(self):
        o = f.office()
        items = [dict(i) for i in f.passport_service().definition.suggested_documents]
        for i in items:
            if i["code"] == "photo_2x2":
                i["required"] = False
        with self.assertRaises(ValidationError):
            docs.publish_template(f.manager(o), f.passport_service(), items)
        without_residence = [i for i in items if i["code"] != "residence"]
        with self.assertRaises(ValidationError):
            docs.publish_template(f.manager(o), f.passport_service(), without_residence)

    def test_only_manager_publishes_template(self):
        o = f.office()
        for m in (f.responsible(o), f.colleague(o)):
            with self.assertRaises(PermissionDenied):
                docs.publish_suggested_template(m, f.passport_service())


class FileRulesTests(_MediaMixin, TestCase):
    def test_A07_allowed_types_detected_by_content(self):
        for content, ext in ((JPEG, ".jpg"), (PNG, ".png"), (PDF, ".pdf"), (HEIC, ".heic")):
            self.assertEqual(files.inspect_upload(upload(content))[0], ext)

    def test_A07_rejects_other_types_even_with_image_extension(self):
        fake = upload(b"PK\x03\x04 this is a docx/zip", name="photo.jpg")
        with self.assertRaises(ValidationError):
            files.inspect_upload(fake)
        with self.assertRaises(ValidationError):
            files.inspect_upload(upload(b"", name="empty.pdf"))

    def test_A07_size_limit(self):
        big = upload(JPEG)
        big.size = files.MAX_FILE_SIZE + 1
        with self.assertRaises(ValidationError):
            files.inspect_upload(big)

    def test_A07_naming_and_original_preserved(self):
        case, resp = self.open_case()
        a = docs.upload_document(resp, self.doc(case, "passport_bio_page"), upload())
        c = case.customer
        self.assertTrue(a.display_name.startswith(f"{c.first_name_fa} {c.last_name_fa} - صفحه مشخصات گذرنامه - "))
        self.assertIn(a.stored_file.short_id, a.display_name)
        self.assertTrue(a.display_name.endswith(".jpg"))
        self.assertNotIn("WhatsApp", a.display_name)
        self.assertEqual(a.stored_file.original_name, "WhatsApp Image 2026-11-01.jpeg")
        with a.stored_file.file.open("rb") as fh:
            self.assertEqual(fh.read(), JPEG)

    def test_same_upload_twice_never_overwrites(self):
        case, resp = self.open_case()
        d = self.doc(case, "birth_certificate")
        a1 = docs.upload_document(resp, d, upload())
        a2 = docs.upload_document(resp, d, upload())
        self.assertNotEqual(a1.stored_file.file.name, a2.stored_file.file.name)
        self.assertNotEqual(a1.display_name, a2.display_name)

    def test_multi_page_numbering(self):
        case, resp = self.open_case()
        d = self.doc(case, "birth_certificate")
        pages = [docs.upload_document(resp, d, upload(PDF)).page_number for _ in range(3)]
        self.assertEqual(pages, [1, 2, 3])
        self.assertTrue(docs.upload_document(resp, d, upload()).display_name.endswith(" - صفحه 4.jpg"))

    def test_private_files_have_no_public_url(self):
        case, resp = self.open_case()
        a = docs.upload_document(resp, self.doc(case, "photo_2x2"), upload())
        with self.assertRaises(ValueError):
            a.stored_file.file.url


class StatusTests(_MediaMixin, TestCase):
    def test_A06_received_is_not_approved(self):
        case, resp = self.open_case()
        d = self.doc(case, "passport_bio_page")
        self.assertEqual(d.status, DocumentStatus.NOT_RECEIVED)
        docs.upload_document(resp, d, upload())
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.RECEIVED)
        c = docs.completion(case)
        self.assertEqual((c["received_required"], c["approved_required"], c["total_required"]), (1, 0, 4))

    def test_A06_photo_and_residence_cannot_be_not_needed(self):
        case, resp = self.open_case()
        for code in ("photo_2x2", "residence", "passport_bio_page"):
            with self.assertRaises(ValidationError):
                docs.change_status(resp, self.doc(case, code), DocumentStatus.NOT_NEEDED)
        docs.change_status(resp, self.doc(case, "national_card"), DocumentStatus.NOT_NEEDED)

    def test_approval_needs_file_and_office_responsible(self):
        case, resp = self.open_case()
        d = self.doc(case, "photo_2x2")
        with self.assertRaises(ValidationError):
            docs.change_status(resp, d, DocumentStatus.APPROVED)
        docs.upload_document(resp, d, upload())
        mgr = f.manager(case.office)
        with self.assertRaises(PermissionDenied):
            docs.change_status(mgr, d, DocumentStatus.APPROVED)
        docs.change_status(resp, d, DocumentStatus.APPROVED)

    def test_birth_certificate_every_page_approved_separately(self):
        case, resp = self.open_case()
        d = self.doc(case, "birth_certificate")
        p1 = docs.upload_document(resp, d, upload())
        p2 = docs.upload_document(resp, d, upload())
        docs.approve_page(resp, p1)
        with self.assertRaises(ValidationError):
            docs.change_status(resp, d, DocumentStatus.APPROVED)
        docs.approve_page(resp, p2)
        docs.change_status(resp, d, DocumentStatus.APPROVED)

    def test_set_aside_and_restore(self):
        case, resp = self.open_case()
        d = self.doc(case, "residence")
        a = docs.upload_document(resp, d, upload())
        docs.set_aside(resp, a)
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.NOT_RECEIVED)
        self.assertTrue(StoredFile.objects.filter(pk=a.stored_file_id).exists())
        docs.restore(resp, a)
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.RECEIVED)
        actions = set(case.office.action_logs.values_list("action", flat=True))
        self.assertTrue({"documents.set_aside", "documents.restored"} <= actions)

    def test_missing_documents_text(self):
        case, resp = self.open_case()
        docs.upload_document(resp, self.doc(case, "passport_bio_page"), upload())
        text = docs.missing_documents_text(resp, case)
        self.assertIn("شناسنامه (همه صفحات)", text)
        self.assertIn("عکس پرسنلی ۲×۲", text)
        self.assertNotIn("صفحه مشخصات گذرنامه", text)
        self.assertNotIn("کارت ملی", text)


class ReuseTests(_MediaMixin, TestCase):
    def test_A08_reuse_without_copy_and_needs_new_review(self):
        o = f.office()
        resp = f.responsible(o)
        cust = f.customer(o)
        first, _ = cases.open_case(resp, cust, f.passport_service())
        a = docs.upload_document(resp, self.doc(first, "birth_certificate"), upload())
        docs.approve_page(resp, a)
        docs.change_status(resp, self.doc(first, "birth_certificate"), DocumentStatus.APPROVED)
        for code in first.workflow.codes()[1:]:
            first = cases.approve_status_change(resp, first, code)
        second, _ = cases.open_case(resp, cust, f.passport_service())
        self.assertIn(a.stored_file, docs.reusable_files(resp, second))
        before = StoredFile.objects.count()
        reused = docs.reuse_file(resp, self.doc(second, "birth_certificate"), a.stored_file)
        self.assertEqual(StoredFile.objects.count(), before)
        self.assertEqual(reused.stored_file_id, a.stored_file_id)
        self.assertEqual(self.doc(second, "birth_certificate").status, DocumentStatus.RECEIVED)

    def test_cannot_reuse_other_customer_file(self):
        o = f.office()
        case_a, resp = self.open_case(o)
        case_b, _ = cases.open_case(resp, f.customer(o), f.passport_service())
        a = docs.upload_document(resp, self.doc(case_a, "photo_2x2"), upload())
        with self.assertRaises(PermissionDenied):
            docs.reuse_file(resp, self.doc(case_b, "photo_2x2"), a.stored_file)


class DocumentAccessTests(_MediaMixin, TestCase):
    def test_A01_other_office_cannot_touch_documents(self):
        case, _ = self.open_case()
        outsider = f.responsible(f.office())
        d = self.doc(case, "photo_2x2")
        with self.assertRaises(PermissionDenied):
            docs.upload_document(outsider, d, upload())
        with self.assertRaises(PermissionDenied):
            docs.case_documents(outsider, case)
        with self.assertRaises(PermissionDenied):
            docs.change_status(outsider, d, DocumentStatus.NOT_NEEDED)

    def test_A02_colleague_only_on_assigned_case(self):
        case, resp = self.open_case()
        col = f.colleague(case.office)
        d = self.doc(case, "photo_2x2")
        with self.assertRaises(PermissionDenied):
            docs.upload_document(col, d, upload())
        cases.assign_case(resp, case, col)
        a = docs.upload_document(col, d, upload())
        with self.assertRaises(PermissionDenied):
            docs.approve_page(col, a)
        with self.assertRaises(PermissionDenied):
            docs.change_status(col, d, DocumentStatus.APPROVED)
