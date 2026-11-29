"""
آزمون رابط کاربری (قدم ۳) از مسیر واقعی HTTP: A01، A02، A17، A20 و جریان تشکیل پرونده.
"""

import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.core.digits import to_persian
from dastyar.cases.models import Case
from dastyar.core.models import UserTheme
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentStatus

from . import factories as f

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def tiny_pdf():
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(100, 750, "TEST PAGE 1")
    c.showPage()
    c.drawString(100, 750, "TEST PAGE 2")
    c.save()
    return buf.getvalue()


def real_heic():
    import pillow_heif
    from PIL import Image

    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 120, 90)).save(buf, format="HEIF")
    return buf.getvalue()


class WebTestBase(TestCase):
    def setUp(self):
        self._media = tempfile.mkdtemp(prefix="dastyar-web-media-")
        o = override_settings(PRIVATE_MEDIA_ROOT=self._media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, self._media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.case, _ = cases.open_case(self.resp, f.customer(self.office, "ZETA"), f.passport_service())

    def login(self, membership):
        self.client.force_login(membership.user)

    def doc(self, code, case=None):
        return (case or self.case).documents.get(item__code=code)


class AuthTests(WebTestBase):
    def test_anonymous_redirected_to_login(self):
        for url in (reverse("today"), reverse("case_detail", args=[self.case.pk])):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertIn(reverse("login"), r["Location"])

    def test_login_page_renders_rtl(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, 'dir="rtl"')
        self.assertContains(r, "ورود به سامانه")

    def test_user_without_membership_is_denied(self):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user("no-office-user", password="x-Test-Pass-123")
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("today")).status_code, 403)


class PagesTests(WebTestBase):
    def test_all_main_pages_render(self):
        self.login(self.resp)
        for name in ("today", "case_list", "case_search", "case_new", "settings", "help"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200, name)
            self.assertContains(r, "میز کار امروز")
            self.assertContains(r, "سامانه میخک")
        for tab in ("summary", "documents", "profile", "costs", "history"):
            r = self.client.get(reverse("case_detail", args=[self.case.pk]) + f"?tab={tab}")
            self.assertEqual(r.status_code, 200, tab)

    def test_search_by_number_and_phone(self):
        self.case.customer.phone_mobile = "416-555-0199"
        self.case.customer.save()
        self.login(self.resp)
        r = self.client.get(reverse("case_search"), {"q": self.case.number})
        self.assertContains(r, to_persian(self.case.number))
        r = self.client.get(reverse("case_search"), {"q": "5550199"})
        self.assertContains(r, to_persian(self.case.number))
        r = self.client.get(reverse("case_search"), {"q": "NOSUCHNAME"})
        self.assertNotContains(r, to_persian(self.case.number))

    def test_search_ignores_spaces_in_names(self):
        c, _ = cases.open_case(self.resp, f.customer(self.office, "MIRZAEI RAD", "میرزایی راد"), f.passport_service())
        self.login(self.resp)
        for q in ("میرزاییراد", "میرزایی راد", "میرزایی‌راد", "MIRZAEIRAD", "mirzaei rad", "میرزاییراد-0002"):
            self.assertContains(self.client.get(reverse("case_search"), {"q": q}), "میرزایی راد-۰۰۰۲", msg_prefix=q)
        r = self.client.get(reverse("case_search"), {"q": "NOSUCHNAME"})
        self.assertNotContains(r, to_persian(self.case.number))


class NewCaseFlowTests(WebTestBase):
    def post_new(self, **extra):
        data = {
            "service": f.passport_service().pk,
            "first_name_fa": "آزمون", "last_name_fa": "نمونه",
            "first_name_en": "test", "last_name_en": "eta",
            "national_id": "", "phone_mobile": "",
        }
        data.update(extra)
        return self.client.post(reverse("case_new"), data)

    def test_create_case(self):
        self.login(self.resp)
        r = self.post_new()
        case = Case.objects.get(number__startswith="نمونه-")
        self.assertRedirects(r, reverse("case_detail", args=[case.pk]) + "?tab=documents")

    def test_duplicate_national_id_warns_then_connects(self):
        nid = f.national_id(555666777)
        existing = self.case.customer
        existing.national_id = nid
        existing.save()
        # پرونده قبلی بسته شود تا اتصال به همان مشتری پرونده جدید بسازد
        for code in self.case.workflow.codes()[1:]:
            cases.approve_status_change(self.resp, self.case, code)
        self.login(self.resp)
        r = self.post_new(national_id=nid)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "ممکن است این مشتری قبلاً ثبت شده باشد")
        self.assertEqual(Case.objects.count(), 1)
        r = self.post_new(national_id=nid, customer_choice=str(existing.pk))
        self.assertEqual(Case.objects.filter(customer=existing).count(), 2)

    def test_colleague_cannot_open_new_case_page(self):
        self.login(f.colleague(self.office))
        self.assertEqual(self.client.get(reverse("case_new")).status_code, 403)
        self.assertEqual(self.post_new().status_code, 403)

    def test_invalid_national_id_rejected(self):
        self.login(self.resp)
        r = self.post_new(national_id="1234567899")
        self.assertContains(r, "کد ملی معتبر نیست")
        self.assertFalse(Case.objects.filter(number__startswith="نمونه-").exists())


class AccessTests(WebTestBase):
    def test_A01_other_office_gets_404_everywhere(self):
        outsider = f.responsible(f.office())
        a = docs.upload_document(self.resp, self.doc("photo_2x2"), SimpleUploadedFile("p.jpg", JPEG))
        self.login(outsider)
        urls = [
            reverse("case_detail", args=[self.case.pk]),
            reverse("attachment_file", args=[self.case.pk, a.pk]),
            reverse("attachment_preview", args=[self.case.pk, a.pk]),
        ]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        r = self.client.post(reverse("case_status", args=[self.case.pk]), {"to_status": "awaiting_documents"})
        self.assertEqual(r.status_code, 404)
        self.assertNotContains(self.client.get(reverse("case_list")), to_persian(self.case.number))

    def test_A02_colleague_sees_only_assigned(self):
        col = f.colleague(self.office)
        self.login(col)
        self.assertEqual(self.client.get(reverse("case_detail", args=[self.case.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("today")), to_persian(self.case.number))
        cases.assign_case(self.resp, self.case, col)
        self.assertEqual(self.client.get(reverse("case_detail", args=[self.case.pk])).status_code, 200)

    def test_A02_direct_post_blocked_not_just_hidden_button(self):
        mgr = f.manager(self.office)
        self.login(mgr)
        page = self.client.get(reverse("case_detail", args=[self.case.pk]))
        self.assertNotContains(page, "تأیید و رفتن به")
        self.client.post(reverse("case_status", args=[self.case.pk]), {"to_status": "awaiting_documents"})
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, "new")

    def test_A17_file_response_is_private(self):
        a = docs.upload_document(self.resp, self.doc("photo_2x2"), SimpleUploadedFile("p.jpg", JPEG))
        self.login(self.resp)
        r = self.client.get(reverse("attachment_file", args=[self.case.pk, a.pk]) + "?download=1")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertTrue(r["Content-Disposition"].startswith("attachment;"))
        self.assertEqual(r.content, JPEG)


class DocumentUiTests(WebTestBase):
    def test_upload_status_and_set_aside_via_ui(self):
        self.login(self.resp)
        d = self.doc("passport_bio_page")
        url = reverse("document_upload", args=[self.case.pk, d.pk])
        self.client.post(url, {"file": SimpleUploadedFile("WhatsApp Image.jpg", JPEG)})
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.RECEIVED)
        self.client.post(reverse("document_status", args=[self.case.pk, d.pk]), {"status": "approved"})
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.APPROVED)
        a = d.attachments.get()
        self.client.post(reverse("attachment_action", args=[self.case.pk, a.pk]), {"action": "set_aside"})
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.NOT_RECEIVED)

    def test_bad_file_shows_error_not_crash(self):
        self.login(self.resp)
        d = self.doc("photo_2x2")
        r = self.client.post(
            reverse("document_upload", args=[self.case.pk, d.pk]),
            {"file": SimpleUploadedFile("x.docx", b"PK\x03\x04zip")}, follow=True,
        )
        self.assertContains(r, "فقط فایل عکس")

    def test_pdf_preview_pages_render_as_png(self):
        a = docs.upload_document(self.resp, self.doc("birth_certificate"), SimpleUploadedFile("b.pdf", tiny_pdf()))
        self.login(self.resp)
        r = self.client.get(reverse("attachment_preview", args=[self.case.pk, a.pk]))
        self.assertContains(r, "pages/2.png")
        png = self.client.get(reverse("attachment_page", args=[self.case.pk, a.pk, 1]))
        self.assertEqual(png["Content-Type"], "image/png")
        self.assertTrue(png.content.startswith(b"\x89PNG"))
        self.assertEqual(self.client.get(reverse("attachment_page", args=[self.case.pk, a.pk, 9])).status_code, 404)

    def test_heic_converted_to_jpg_original_kept(self):
        heic = real_heic()
        a = docs.upload_document(self.resp, self.doc("photo_2x2"), SimpleUploadedFile("IMG.HEIC", heic))
        self.assertTrue(a.display_name.endswith(".jpg"))
        with a.stored_file.file.open("rb") as fh:
            self.assertEqual(fh.read(), heic)
        self.login(self.resp)
        r = self.client.get(reverse("attachment_file", args=[self.case.pk, a.pk]))
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertTrue(r.content.startswith(b"\xff\xd8"))

    def test_broken_heic_gives_clear_error(self):
        broken = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
        self.login(self.resp)
        d = self.doc("photo_2x2")
        r = self.client.post(
            reverse("document_upload", args=[self.case.pk, d.pk]),
            {"file": SimpleUploadedFile("x.heic", broken)}, follow=True,
        )
        self.assertContains(r, "JPG بفرستید")

    def test_colleague_can_set_not_needed_on_assigned_case(self):
        col = f.colleague(self.office)
        cases.assign_case(self.resp, self.case, col)
        self.login(col)
        d = self.doc("national_card")
        self.client.post(reverse("document_status", args=[self.case.pk, d.pk]), {"status": "not_needed"})
        d.refresh_from_db()
        self.assertEqual(d.status, DocumentStatus.NOT_NEEDED)


class ThemeTests(WebTestBase):
    def test_A20_personal_theme_only_for_that_user(self):
        mgr = f.manager(self.office)
        self.login(self.resp)
        self.client.post(reverse("settings"), {"primary": "#123456", "background": "#FFFFFF", "text": "#000000"})
        self.assertContains(self.client.get(reverse("today")), "--primary: #123456")
        self.client.force_login(mgr.user)
        self.assertContains(self.client.get(reverse("today")), "--primary: #176A5B")
        self.client.force_login(self.resp.user)
        self.client.post(reverse("settings"), {"action": "reset"})
        self.assertEqual(UserTheme.objects.get(user=self.resp.user).primary, "#176A5B")

    def test_invalid_hex_rejected(self):
        self.login(self.resp)
        r = self.client.post(reverse("settings"), {"primary": "red;}", "background": "#FFFFFF", "text": "#000000"})
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(self.client.get(reverse("today")), "red;}")


class PaletteTests(WebTestBase):
    """docs/palette-change-2026-11-28.md: پالت فقط سبز و کرمی؛ مرجانی هیچ‌جا."""

    CORAL = "e8795b"

    def test_no_coral_in_stylesheet_or_pages(self):
        from django.conf import settings

        css = (settings.BASE_DIR / "static" / "dastyar" / "app.css").read_text().lower()
        self.assertNotIn(self.CORAL, css)
        self.assertIn("--primary: #176a5b", css)
        self.login(self.resp)
        for name in ("today", "case_list", "settings", "help", "case_new"):
            self.assertNotIn(self.CORAL, self.client.get(reverse(name)).content.decode().lower(), name)

    def test_coral_cannot_be_chosen_as_theme(self):
        self.login(self.resp)
        r = self.client.post(reverse("settings"), {"primary": "#e8795b", "background": "#F4F6F5", "text": "#243D42"})
        self.assertContains(r, "این رنگ در پالت اپ نیست")
        self.assertFalse(UserTheme.objects.filter(primary__iexact="#E8795B").exists())
