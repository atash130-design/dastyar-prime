"""
قانون اعداد (docs/cto-answers-5.md): ذخیره لاتین، نمایش فارسی.
ثبت در گزارش پذیرش: نمایش فارسی روی فرم چاپی در A12، و ورودی و جست‌وجوی دو رقمی در A10.
همه داده‌ها ساختگی‌اند.
"""

import io
import re
import shutil
import tempfile
from html.parser import HTMLParser

import pypdfium2 as pdfium
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.cases.models import Case
from dastyar.core import digits
from dastyar.customers.models import Customer
from dastyar.documents import operations as docs
from dastyar.passport_renewal import form001, form001_ops as ops, form001_pdf as fp
from dastyar.passport_renewal.models import Form001Draft

from . import factories as f
from .test_form001 import complete_answers

LATIN_DIGIT = re.compile(r"[0-9]")
FILE_NAME_END = re.compile(r"\.(jpe?g|png|pdf|webp|heic)\s*$", re.I)
HEX_CODE = re.compile(r"#[0-9A-Fa-f]{6}")
# «J-1» نام رده ویزاست و روی خود فرم رسمی لاتین چاپ شده؛ استثنا (در open-items برای تأیید ثبت شده)
OFFICIAL_LATIN_NAMES = re.compile(r"\bJ-1\b")
# شماره‌های تماسی لاتین‌اند (قانون نهایی دور ششم): کد پستی کانادا و تلفن
POSTAL_CODE = re.compile(r"\b[A-Z]\d[A-Z] ?\d[A-Z]\d\b")
PHONE_NUMBER = re.compile(r"\b\d{3}[-. ]?\d{3}[-. ]?\d{4}\b")


def to_fa(text):
    return digits.to_persian(text)


def to_arabic(text):
    return str(text).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


class _Page(HTMLParser):
    """متن دیدنی صفحه + مقدار فیلدها. نام فایل‌ها (کلاس name) و اسکریپت و استایل کنار گذاشته می‌شوند."""

    def __init__(self):
        super().__init__()
        self.text, self.inputs = [], {}
        self._skip = 0
        self._stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        skip = tag in ("script", "style") or "name" in (a.get("class") or "").split()
        if tag not in ("input", "br", "img", "link", "meta", "hr"):
            self._stack.append(skip)
            self._skip += skip
        if tag == "input" and a.get("name"):
            self.inputs.setdefault(a["name"], []).append(a.get("value", ""))  # چند فرم ممکن است نام یکسان داشته باشند

    def handle_endtag(self, tag):
        if tag in ("input", "br", "img", "link", "meta", "hr"):
            return
        if self._stack:
            self._skip -= self._stack.pop()

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.text.append(data.strip())


def page(response):
    p = _Page()
    p.feed(response.content.decode())
    return p


def latin_digit_violations(p):
    bad = []
    for node in p.text:
        if FILE_NAME_END.search(node):
            continue  # نام فایل: شناسه است
        cleaned = PHONE_NUMBER.sub("", POSTAL_CODE.sub("", OFFICIAL_LATIN_NAMES.sub("", HEX_CODE.sub("", node))))
        if LATIN_DIGIT.search(cleaned):
            bad.append(node)
    return bad


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-digits-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office(title="دفتر ارقام")  # نام دفتر، عدد نمایشی نیست
        self.resp = f.responsible(self.office)
        # نام کاربری شناسه‌ای است که مدیر انتخاب می‌کند، نه عدد نمایشی
        for member in self.office.memberships.select_related("user"):
            member.user.username = "person-" + member.role.replace("_", "-")
            member.user.save()
        self.nid = f.national_id(123123123)
        customer = f.customer(self.office, "DIGITS", "ارقام")
        customer.first_name_en = "TESTNAME"  # اسم، عدد نمایشی نیست
        customer.first_name_fa = "نام"
        customer.national_id = self.nid
        customer.phone_mobile = "416-555-0100"
        customer.save()
        self.case, _ = cases.open_case(self.resp, customer, f.passport_service())


class SharedFunctionTests(TestCase):
    def test_round_trip_and_arabic_indic(self):
        self.assertEqual(digits.to_persian("0123456789"), "۰۱۲۳۴۵۶۷۸۹")
        self.assertEqual(digits.to_latin("۰۱۲۳۴۵۶۷۸۹"), "0123456789")
        self.assertEqual(digits.to_latin("٠١٢٣٤٥٦٧٨٩"), "0123456789")
        self.assertEqual(digits.to_persian("٤٥٦"), "۴۵۶")  # عربی هم فارسی نمایش داده می‌شود
        self.assertEqual(digits.to_latin("M۵V ۱A۱ abc ب"), "M5V 1A1 abc ب")
        self.assertEqual((digits.to_persian(None), digits.to_latin(None)), ("", ""))

    def test_other_helpers_use_the_same_function(self):
        from dastyar.core import jalali
        from dastyar.customers.validators import normalize_digits

        self.assertIs(jalali.to_persian_digits, digits.to_persian)
        self.assertEqual(normalize_digits("۱۲۳٤"), "1234")


class StorageIsLatinTests(Base):
    def test_every_numeric_field_stored_latin_from_persian_or_arabic_input(self):
        typed = complete_answers(
            national_id=to_fa(self.nid),
            birth_number=to_arabic("1234"),
            birth_date="۱۳۶۵/۴/۲۱",
            last_exit_date=to_arabic("1400/01/15"),
            form_date="۱۴۰۵/۰۹/۰۸",
            phone=to_fa("416-555-0100"),
            home_phone=to_arabic("4165550101"),
            postal="m۵v ۱a۱",
        )
        draft, errors = ops.save_draft(self.resp, self.case, typed)
        self.assertEqual(errors, {})
        stored = Form001Draft.objects.filter(pk=draft.pk).values().get()
        self.assertEqual(stored["national_id"], self.nid)
        self.assertEqual(stored["birth_number"], "1234")
        self.assertEqual(stored["birth_date"], "1365/04/21")
        self.assertEqual(stored["last_exit_date"], "1400/01/15")
        self.assertEqual(stored["form_date"], "1405/09/08")
        self.assertEqual(stored["phone"], "416-555-0100")  # همان‌طور که تایپ شده؛ فقط ارقام لاتین
        self.assertEqual(stored["home_phone"], "4165550101")
        self.assertEqual(stored["postal"], "M5V 1A1")  # کد پستی: لاتین
        for key in form001.NUMERIC_FIELDS:
            self.assertFalse(re.search("[۰-۹٠-٩]", stored[key]), key)

    def test_latin_input_still_accepted(self):
        draft, errors = ops.save_draft(self.resp, self.case, complete_answers(birth_date="1365/04/21"))
        self.assertEqual((errors, draft.birth_date), ({}, "1365/04/21"))

    def test_validation_runs_on_latin_including_check_digit(self):
        wrong = self.nid[:9] + str((int(self.nid[9]) + 1) % 10)
        _, errors = ops.save_draft(self.resp, self.case, {"national_id": to_fa(wrong)})
        self.assertIn("national_id", errors)
        _, errors = ops.save_draft(self.resp, self.case, {"national_id": to_fa(self.nid)})
        self.assertNotIn("national_id", errors)
        _, errors = ops.save_draft(self.resp, self.case, {"birth_date": to_fa("1986/07/12")})
        self.assertIn("میلادی", errors["birth_date"])  # تاریخ میلادی با ارقام فارسی هم رد می‌شود

    def test_version_snapshot_is_latin(self):
        ops.save_draft(self.resp, self.case, complete_answers(birth_date="۱۳۶۵/۰۴/۲۱", phone=to_fa("416-555-0100")))
        v = ops.approve_version(self.resp, self.case)
        self.assertEqual(v.data["birth_date"], "1365/04/21")
        self.assertEqual(v.data["phone"], "416-555-0100")
        self.assertEqual(v.data["national_id"], self.nid)

    def test_customer_numbers_stored_latin(self):
        c = f.customer(self.office, "SAVELATIN", "ذخیره")
        c.national_id = to_fa(f.national_id(987654321))
        c.phone_mobile = to_fa("416-555-0111")
        c.phone_home = to_arabic("4165550122")
        c.save()
        c.refresh_from_db()
        self.assertEqual(c.national_id, f.national_id(987654321))
        self.assertEqual((c.phone_mobile, c.phone_home), ("416-555-0111", "4165550122"))

    def test_new_case_form_with_persian_digits(self):
        self.client.force_login(self.resp.user)
        nid = f.national_id(246813579)
        r = self.client.post(reverse("case_new"), {
            "service": f.passport_service().pk, "first_name_fa": "آزمون", "last_name_fa": "تازه",
            "first_name_en": "new", "last_name_en": "person", "national_id": to_fa(nid),
            "phone_mobile": to_fa("647-555-0100"),
        })
        self.assertEqual(r.status_code, 302)
        c = Customer.objects.get(national_id=nid)
        self.assertEqual(c.phone_mobile, "647-555-0100")

    def test_duplicate_detection_with_persian_typed_national_id(self):
        self.client.force_login(self.resp.user)
        r = self.client.post(reverse("case_new"), {
            "service": f.passport_service().pk, "first_name_fa": "ا", "last_name_fa": "ب",
            "first_name_en": "a", "last_name_en": "b", "national_id": to_fa(self.nid), "phone_mobile": "",
        })
        self.assertContains(r, "ممکن است این مشتری قبلاً ثبت شده باشد")


class AddressNumbersStayLatinTests(Base):
    """قانون نهایی (دور ششم): شماره‌های تماسی لاتین‌اند: نشانی (خیابان، واحد، شهر، استان، کد پستی) و تلفن."""

    def typed(self):
        return complete_answers(
            address="۱۰۰ Example Street", unit="۱۲B", city="Toronto ۲", province="ON", postal="m۵v ۱a۱",
            phone=to_fa("416-555-0100"), home_phone=to_arabic("4165550101"),
        )

    def test_persian_digits_typed_in_address_are_stored_latin(self):
        draft, errors = ops.save_draft(self.resp, self.case, self.typed())
        self.assertEqual(errors, {})
        stored = Form001Draft.objects.filter(pk=draft.pk).values().get()
        self.assertEqual(
            (stored["address"], stored["unit"], stored["city"], stored["postal"], stored["phone"], stored["home_phone"]),
            ("100 Example Street", "12B", "Toronto 2", "M5V 1A1", "416-555-0100", "4165550101"),
        )

    def test_address_numbers_shown_latin_in_the_app(self):
        ops.save_draft(self.resp, self.case, self.typed())
        self.client.force_login(self.resp.user)
        r = self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")
        inputs = page(r).inputs
        for name, value in (
            ("address", "100 Example Street"), ("unit", "12B"), ("postal", "M5V 1A1"),
            ("phone", "416-555-0100"), ("home_phone", "4165550101"),
        ):
            self.assertEqual(inputs[name][-1], value, name)
        # عددهای خواندنی و چک‌کردنی (کد ملی، تاریخ‌ها) فارسی می‌مانند؛ تلفن لاتین است
        self.assertEqual(inputs["birth_date"][-1], "۱۳۶۵/۰۴/۲۱")
        self.assertEqual(inputs["phone"][-1], "416-555-0100")

    def test_address_numbers_printed_latin_on_the_form(self):
        ops.save_draft(self.resp, self.case, self.typed())
        values = form001_ops_snapshot(self.case)
        pdf = pdfium.PdfDocument(fp.build_overlay(values))
        try:
            text = pdf[0].get_textpage().get_text_range()
        finally:
            pdf.close()
        self.assertIn("100 Example Street", text)
        self.assertIn("12B", text)
        self.assertIn("M5V 1A1", text)
        self.assertIn("416-555-0100", text)
        self.assertNotIn("۴۱۶", text)
        self.assertNotIn("۱۰۰ Example", text)
        self.assertNotIn("M۵V", text)
        self.assertIn("۱۳۶۵/۰۴/۲۱", text)  # تاریخ تولد هنوز فارسی چاپ می‌شود


def form001_ops_snapshot(case):
    return ops.snapshot(Form001Draft.objects.get(case=case))


class DisplayIsPersianTests(Base):
    def fill_and_save(self):
        ops.save_draft(self.resp, self.case, complete_answers(address="Example Street", unit="", city="Toronto"))
        return ops.approve_version(self.resp, self.case)

    def profile(self):
        self.client.force_login(self.resp.user)
        return self.client.get(reverse("case_detail", args=[self.case.pk]) + "?tab=profile")

    def test_form_inputs_show_persian_digits_but_not_for_latin_text(self):
        ops.save_draft(self.resp, self.case, complete_answers(address="100 Example Street", unit="12B"))
        inputs = page(self.profile()).inputs
        self.assertEqual(inputs["national_id"][-1], to_fa(self.nid))
        self.assertEqual(inputs["birth_date"][-1], "۱۳۶۵/۰۴/۲۱")
        self.assertEqual(inputs["phone"][-1], "416-555-0100")  # تلفن: شماره تماسی، لاتین
        self.assertEqual(inputs["postal"][-1], "M5V 1A1")  # کد پستی بخشی از نشانی است: لاتین
        self.assertEqual(inputs["form_date"][-1], "۱۴۰۵/۰۹/۰۸")
        # نشانی انگلیسی، واحد، کد پستی، تلفن و ایمیل لاتین می‌مانند
        self.assertEqual(inputs["address"][-1], "100 Example Street")
        self.assertEqual(inputs["unit"][-1], "12B")
        self.assertEqual(inputs["email"][-1], "test@example.com")

    def test_customer_form_and_suggestions_show_persian(self):
        r = self.profile()
        p = page(r)
        # فرم مشخصات مشتری اول می‌آید، پرسشنامه ۰۰۱ بعد از آن
        self.assertEqual(p.inputs["phone_mobile"][0], "416-555-0100")  # تلفن لاتین
        self.assertEqual(p.inputs["national_id"][0], to_fa(self.nid))
        # پرسشنامه هنوز تأیید نشده؛ کد ملی فقط پیشنهادی و پیش‌پُر (فارسی) است
        self.assertEqual(p.inputs["national_id"][-1], to_fa(self.nid))
        self.assertContains(r, to_fa(self.nid))  # پیشنهاد کد ملی از مشخصات مشتری

    def test_saved_version_table_shows_persian(self):
        self.fill_and_save()
        text = " ".join(page(self.profile()).text)
        self.assertIn("۱۳۶۵/۰۴/۲۱", text)
        self.assertIn(to_fa(self.nid), text)
        self.assertNotIn("1365/04/21", text)

    def test_case_number_and_dates_in_lists_are_persian(self):
        self.client.force_login(self.resp.user)
        r = self.client.get(reverse("case_list"))
        self.assertContains(r, digits.to_persian(self.case.number))
        self.assertNotContains(r, self.case.number)
        self.assertContains(r, "416-555-0100")  # تلفن لاتین (کپی و شماره‌گیری)
        self.assertNotContains(r, "۴۱۶-۵۵۵-۰۱۰۰")

    def test_no_latin_digits_anywhere_in_visible_text(self):
        """همه صفحه‌های اپ: هیچ رقم لاتینی در متن دیدنی نیست (به‌جز نام فایل، کد رنگ و نشانی/ایمیل انگلیسی)."""
        self.fill_and_save()
        doc = self.case.documents.get(item__code="photo_2x2")
        docs.upload_document(self.resp, doc, SimpleUploadedFile("scan.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 64))
        self.client.force_login(self.resp.user)
        urls = [reverse("today"), reverse("case_list"), reverse("case_search") + "?q=ارقام", reverse("help"),
                reverse("case_new")]
        urls += [reverse("case_detail", args=[self.case.pk]) + f"?tab={t}"
                 for t in ("summary", "documents", "profile", "costs", "history")]
        for url in urls:
            p = page(self.client.get(url))
            self.assertEqual(latin_digit_violations(p), [], url)

    def test_messages_use_persian_digits(self):
        self.client.force_login(self.resp.user)
        r = self.client.post(reverse("case_new"), {
            "service": f.passport_service().pk, "first_name_fa": "آ", "last_name_fa": "تازه",
            "first_name_en": "a", "last_name_en": "taze", "national_id": "", "phone_mobile": "",
        }, follow=True)
        self.assertContains(r, "تازه-۰۰۰۲ تشکیل شد")

    def test_missing_documents_text_uses_persian_numbering(self):
        self.assertIn("۱. ", docs.missing_documents_text(self.resp, self.case))


class SearchAcceptsBothDigitsTests(Base):
    def search(self, q, **extra):
        self.client.force_login(self.resp.user)
        return self.client.get(reverse("case_search"), {"q": q, **extra})

    def test_phone_with_persian_and_arabic_digits(self):
        for q in ("5550100", to_fa("5550100"), to_arabic("5550100"), to_fa("416-555-0100")):
            self.assertContains(self.search(q), digits.to_persian(self.case.number), msg_prefix=q)

    def test_case_number_typed_in_any_digits(self):
        typed = self.case.number
        for q in (typed, to_fa(typed), to_arabic(typed)):
            self.assertContains(self.search(q), digits.to_persian(self.case.number), msg_prefix=q)

    def test_no_match_still_empty(self):
        self.assertNotContains(self.search(to_fa("9999999")), digits.to_persian(self.case.number))

    def test_year_filter_in_persian_digits(self):
        year = Case.objects.get(pk=self.case.pk).created_at.year
        self.assertContains(self.search("", year=to_fa(year)), digits.to_persian(self.case.number))
        self.assertNotContains(self.search("", year=to_fa(year - 5)), digits.to_persian(self.case.number))


class PrintedFormUsesPersianDigitsTests(Base):
    def overlay_text(self, values, **kw):
        pdf = pdfium.PdfDocument(fp.build_overlay(values, **kw))
        try:
            return pdf[0].get_textpage().get_text_range()
        finally:
            pdf.close()

    def stored_values(self, **overrides):
        data = complete_answers(**overrides)
        return {k: form001.normalize(k, v) for k, v in data.items()}

    def test_numeric_values_printed_in_persian_digits(self):
        text = self.overlay_text(self.stored_values(address="Example Street", unit="12B"))
        compact = text.replace(" ", "")
        self.assertIn(to_fa(complete_answers()["national_id"]), compact)  # کد ملی رقم‌به‌رقم در خانه‌ها
        self.assertIn("۱۳۶۵/۰۴/۲۱", text)  # تاریخ تولد
        self.assertIn("۱۴۰۰/۰۱/۱۵", text)  # تاریخ خروج
        self.assertIn("۱۴۰۵/۰۹/۰۸", text)  # تاریخ فرم
        self.assertIn("416-555-0100", text)  # تلفن: لاتین
        self.assertIn("M5V 1A1", text)  # کد پستی: نشانی است، لاتین
        self.assertIn("۱۲۳۴", text)  # شماره شناسنامه

    def test_no_latin_digits_from_numeric_fields_on_the_printed_layer(self):
        text = self.overlay_text(self.stored_values(address="Example Street", unit=""))
        for latin in ("1365", "1400/", "1405", "1234"):
            self.assertNotIn(latin, text)

    def test_latin_exceptions_stay_latin(self):
        text = self.overlay_text(self.stored_values(address="100 Example Street", unit="12B"))
        self.assertIn("100 Example Street", text)
        self.assertIn("12B", text)
        self.assertIn("M5V 1A1", text)
        self.assertIn("test@example.com", text)

    def test_saved_pdf_is_persian_but_data_and_filename_follow_their_own_rules(self):
        ops.save_draft(self.resp, self.case, complete_answers(address="Example Street", unit=""))
        v = ops.approve_version(self.resp, self.case)
        self.assertEqual(v.data["birth_date"], "1365/04/21")  # ذخیره لاتین؛ هرچه به میخک می‌رود لاتین است
        self.assertTrue(fp.output_filename(v.data).startswith("فرم 001 - "))  # نام فایل طبق بند ۱۰۴
        with v.pdf_file.open("rb") as fh:
            pdf = pdfium.PdfDocument(fh.read())
        try:
            text = pdf[0].get_textpage().get_text_range()
        finally:
            pdf.close()
        self.assertIn("۱۳۶۵/۰۴/۲۱", text)


class ScannerGuardTests(TestCase):
    """پویش رقم لاتین باید واقعاً بتواند تخلف را پیدا کند؛ وگرنه آزمون بالا بی‌اثر است."""

    def scan(self, html):
        p = _Page()
        p.feed(html)
        return latin_digit_violations(p)

    def test_detects_latin_digits_in_visible_text(self):
        self.assertEqual(self.scan("<p>پرونده 123</p>"), ["پرونده 123"])
        self.assertEqual(self.scan("<td><bdi>2026-11-29</bdi></td>"), ["2026-11-29"])

    def test_allows_only_the_documented_exceptions(self):
        self.assertEqual(self.scan('<span class="name">نام 2026 scan.jpg</span>'), [])
        self.assertEqual(self.scan("<p>رنگ #176A5B</p>"), [])
        self.assertEqual(self.scan("<p>ویزای J-1</p>"), [])
        self.assertEqual(self.scan("<script>var a = 1;</script><style>.a{top:1px}</style><p>ok</p>"), [])
        self.assertEqual(self.scan("<p>پرونده ۱۲۳</p>"), [])
        self.assertEqual(self.scan("<td>M5V 1A1</td>"), [])  # کد پستی کانادا (نشانی)
        self.assertEqual(self.scan("<td>416-555-0100</td>"), [])  # تلفن لاتین
        self.assertEqual(self.scan("<td>12345</td>"), ["12345"])  # عدد دیگر همچنان تخلف است
