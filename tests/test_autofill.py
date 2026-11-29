"""
پر کردن خودکار فیلدهای خالی فرم ۰۰۱ (docs/cto-answers-9.md):
- فقط پیشنهاد؛ هیچ‌چیز بدون تأیید ذخیره نمی‌شود و چاپ نمی‌شود.
- نام لاتین فقط از منبع گذرنامه؛ هرگز از برگردان فارسی؛ بدون منبع فیلد خالی می‌ماند.
- ویرایش یک فیلد، فیلدهای دیگر را پاک نمی‌کند.
همه داده‌ها ساختگی‌اند.
"""

import shutil
import tempfile
from html.parser import HTMLParser

from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.core.digits import to_persian
from dastyar.customers.models import Customer
from dastyar.passport_renewal import form001, form001_ops as ops
from dastyar.passport_renewal.models import Form001Draft

from . import factories as f


class _Inputs(HTMLParser):
    """ورودی‌های صفحه: آخرین ورودی هر نام (پرسشنامه بعد از فرم مشخصات مشتری می‌آید) با کلاس و مقدار."""

    def __init__(self):
        super().__init__()
        self.inputs = {}
        self.text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("name"):
            self.inputs[a["name"]] = {"value": a.get("value", ""), "class": a.get("class", ""), "type": a.get("type", "")}

    def handle_data(self, data):
        if data.strip():
            self.text.append(data.strip())


def parse(response):
    p = _Inputs()
    p.feed(response.content.decode())
    return p


class Base(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-autofill-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.nid = f.national_id(123123123)
        c = f.customer(self.office, "MIRZAEI RAD", "میرزایی راد")
        c.first_name_fa, c.first_name_en = "علی‌رضا", "ALIREZA"
        c.national_id, c.phone_mobile, c.email = self.nid, "416-555-0100", "test@example.com"
        c.save()
        self.customer = c
        self.case, _ = cases.open_case(self.resp, c, f.passport_service())
        self.url = reverse("case_detail", args=[self.case.pk]) + "?tab=profile"

    def page(self):
        self.client.force_login(self.resp.user)
        return parse(self.client.get(self.url))

    def draft(self):
        return Form001Draft.objects.get(case=self.case)

    def post_page_as_rendered(self, edits=None):
        """ارسال فرم دقیقاً همان‌طور که مرورگر می‌فرستد: همه ورودی‌های پرسشنامه + نشانگرهای پیشنهاد."""
        p = self.page()
        data = {}
        for key, info in p.inputs.items():
            if key in form001.FIELD_KEYS or key.startswith("suggested__"):
                data[key] = info["value"]
        data.update(edits or {})
        return self.client.post(reverse("form001_save", args=[self.case.pk]), data, follow=True)


class SuggestionsAreNotSavedTests(Base):
    def test_empty_fields_are_prefilled_as_unconfirmed_suggestions_but_nothing_is_saved(self):
        p = self.page()
        expect = {
            "first_name": "علی‌رضا", "last_name": "میرزایی راد", "first_en": "ALIREZA", "last_en": "MIRZAEI RAD",
            "national_id": to_persian(self.nid), "phone": "416-555-0100", "email": "test@example.com",
        }
        for key, value in expect.items():
            self.assertEqual(p.inputs[key]["value"], value, key)
            self.assertIn("is-suggested", p.inputs[key]["class"], key)
            self.assertIn("suggested__" + key, p.inputs, key)
        # هیچ‌چیز ذخیره نشده است (حتی با باز شدن صفحه)
        draft = self.draft()
        for key in expect:
            self.assertEqual(getattr(draft, key), "", key)
        # و روی فرم چاپی هم نمی‌آید
        self.assertEqual(ops.snapshot(draft)["first_en"], "")
        self.assertIn("پیشنهادی — تأییدنشده", " ".join(p.text))

    def test_form_date_is_only_a_suggestion_too(self):
        p = self.page()
        self.assertIn("is-suggested", p.inputs["form_date"]["class"])
        self.assertEqual(self.draft().form_date, "")

    def test_saving_the_page_untouched_does_not_save_suggestions(self):
        r = self.post_page_as_rendered()
        draft = self.draft()
        for key in ("first_name", "last_name", "first_en", "last_en", "national_id", "phone", "email", "form_date"):
            self.assertEqual(getattr(draft, key), "", key)
        self.assertContains(r, "مقدار پیشنهادی هنوز تأیید نشده و ذخیره نشد")

    def test_editing_a_suggested_field_saves_only_that_corrected_value(self):
        self.post_page_as_rendered(edits={"first_en": "ALI REZA"})
        draft = self.draft()
        self.assertEqual(draft.first_en, "ALI REZA")  # اصلاح صاحب کار
        for key in ("last_en", "last_name", "national_id", "phone"):
            self.assertEqual(getattr(draft, key), "", key)  # بقیه پیشنهادها دست‌نخورده و ذخیره‌نشده

    def test_explicit_typing_without_markers_still_saves_as_before(self):
        self.client.force_login(self.resp.user)
        self.client.post(reverse("form001_save", args=[self.case.pk]), {"city": "Toronto", "first_en": "ALIREZA"})
        self.assertEqual(self.draft().first_en, "ALIREZA")  # بدون نشانگر پیشنهاد، ورودی صاحب کار است

    def test_confirm_one_then_all(self):
        self.client.force_login(self.resp.user)
        self.page()
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"key": "first_en"})
        draft = self.draft()
        self.assertEqual((draft.first_en, draft.last_en, draft.phone), ("ALIREZA", "", ""))
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"all": "1"})
        draft = self.draft()
        self.assertEqual((draft.last_en, draft.phone, draft.national_id), ("MIRZAEI RAD", "416-555-0100", self.nid))
        p = self.page()
        self.assertNotIn("is-suggested", p.inputs["first_en"]["class"])  # تأییدشده دیگر پیشنهادی نیست

    def test_confirmed_values_do_not_clear_other_fields_when_one_is_edited(self):
        self.client.force_login(self.resp.user)
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"all": "1"})
        before = ops.data_of(self.draft())
        ops.save_draft(self.resp, self.case, {"city": "Ottawa"})
        after = ops.data_of(self.draft())
        self.assertEqual({k for k in before if before[k] != after[k]}, {"city"})

    def test_dismissed_suggestion_stays_empty_until_the_source_changes(self):
        self.client.force_login(self.resp.user)
        self.client.post(reverse("form001_dismiss", args=[self.case.pk]), {"key": "phone"})
        self.assertNotIn("is-suggested", self.page().inputs["phone"]["class"])
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"all": "1"})
        self.assertEqual(self.draft().phone, "")  # تأیید همه، ردشده را اعمال نمی‌کند
        self.customer.phone_mobile = "647-555-0111"
        self.customer.save()
        self.assertEqual(self.page().inputs["phone"]["value"], "647-555-0111")  # منبع عوض شد؛ دوباره پیشنهاد

    def test_access_rules_on_confirm_and_dismiss(self):
        outsider = f.responsible(f.office())
        col = f.colleague(self.office)
        for who in (outsider, col):  # دفتر دیگر و همکار محول‌نشده
            self.client.force_login(who.user)
            for name in ("form001_accept", "form001_dismiss"):
                r = self.client.post(reverse(name, args=[self.case.pk]), {"key": "phone"})
                self.assertEqual(r.status_code, 404, (who.role, name))
        cases.assign_case(self.resp, self.case, col)
        self.client.force_login(col.user)
        self.client.post(reverse("form001_accept", args=[self.case.pk]), {"key": "phone"})
        self.assertEqual(self.draft().phone, "416-555-0100")


class LatinNameOnlyFromPassportTests(Base):
    def suggested(self):
        return form001.suggest(self.case, {})

    def test_latin_name_comes_from_the_passport_source(self):
        s = self.suggested()
        self.assertEqual((s["first_en"]["value"], s["last_en"]["value"]), ("ALIREZA", "MIRZAEI RAD"))
        self.assertIn("گذرنامه", s["first_en"]["source"])
        self.customer.latin_name_source = Customer.LATIN_FROM_PASSPORT_READING
        self.customer.save()
        self.assertEqual(self.suggested()["first_en"]["source"], "خواندن گذرنامه")

    def test_without_a_passport_source_the_field_stays_empty(self):
        self.customer.latin_name_source = ""
        self.customer.save()
        s = self.suggested()
        self.assertNotIn("first_en", s)
        self.assertNotIn("last_en", s)
        self.assertIn("first_name", s)  # نام فارسی همچنان از مشخصات مشتری پیشنهاد می‌شود
        p = self.page()
        self.assertEqual(p.inputs["first_en"]["value"], "")
        self.assertNotIn("suggested__first_en", p.inputs)

    def test_never_built_from_the_persian_name(self):
        # فقط نام فارسی هست، نام لاتین نیست: هیچ برگردانی ساخته نمی‌شود
        self.customer.first_name_en = self.customer.last_name_en = ""
        self.customer.save()
        s = self.suggested()
        self.assertNotIn("first_en", s)
        self.assertNotIn("last_en", s)
        self.assertEqual(self.page().inputs["first_en"]["value"], "")
        # تغییر نام فارسی هیچ اثری روی پیشنهاد لاتین ندارد
        self.customer.first_name_en, self.customer.last_name_en = "ALIREZA", "MIRZAEI RAD"
        self.customer.first_name_fa, self.customer.last_name_fa = "محمد", "حسینی"
        self.customer.save()
        s = self.suggested()
        self.assertEqual((s["first_en"]["value"], s["last_en"]["value"]), ("ALIREZA", "MIRZAEI RAD"))

    def test_father_latin_name_is_never_suggested(self):
        self.assertNotIn("father_en", self.suggested())
        self.assertNotIn("father", self.suggested())  # برای نام پدر هیچ منبعی نیست

    def test_spelling_is_exactly_the_passport_spelling(self):
        self.customer.first_name_en, self.customer.last_name_en = "MOHAMMAD-ALI", "O'BRIEN  SMITH"
        self.customer.save()
        s = self.suggested()
        self.assertEqual((s["first_en"]["value"], s["last_en"]["value"]), ("MOHAMMAD-ALI", "O'BRIEN SMITH"))

    def test_case_opening_form_records_the_passport_source(self):
        self.client.force_login(self.resp.user)
        self.client.post(reverse("case_new"), {
            "service": f.passport_service().pk, "first_name_fa": "آزمون", "last_name_fa": "تازه",
            "first_name_en": "azmoon", "last_name_en": "taze", "national_id": "", "phone_mobile": "",
        })
        c = Customer.objects.get(last_name_en="TAZE")
        self.assertEqual(c.latin_name_source, Customer.LATIN_FROM_PASSPORT_ENTRY)

    def test_editing_customer_does_not_invent_a_source(self):
        self.customer.latin_name_source = ""
        self.customer.save()
        from dastyar.customers import operations as customers

        customers.update_customer(self.resp, self.case, {"first_name_en": "ALIREZA"})
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.latin_name_source, "")
        self.assertNotIn("first_en", self.suggested())


class UnreadDocumentLeavesFieldsEmptyTests(Base):
    def test_no_source_value_means_no_suggestion_and_empty_field(self):
        c = f.customer(self.office, "BARE", "ساده")  # بدون کد ملی، تلفن و ایمیل
        case, _ = cases.open_case(self.resp, c, f.passport_service())
        s = form001.suggest(case, {})
        for key in ("national_id", "phone", "home_phone", "email", "birth_date", "birth_place", "father",
                    "father_en", "address", "postal", "education", "gender", "residence_type"):
            self.assertNotIn(key, s, key)
        self.client.force_login(self.resp.user)
        p = parse(self.client.get(reverse("case_detail", args=[case.pk]) + "?tab=profile"))
        for key in ("national_id", "phone", "email", "birth_date", "address"):
            self.assertEqual(p.inputs[key]["value"], "", key)
            self.assertNotIn("is-suggested", p.inputs[key]["class"], key)

    def test_issue_place_and_border_defaults_still_need_separate_confirmation(self):
        ops.save_draft(self.resp, self.case, {"birth_place": "شیراز"})
        s = ops.suggestions(self.resp, self.case)
        self.assertTrue(s["issue_place"]["needs_review"])
        self.assertTrue(s["last_exit_border"]["needs_review"])
        ops.accept_suggestions(self.resp, self.case, ["issue_place"])
        self.assertIn("issue_place", self.draft().needs_review)
        self.assertFalse(ops.status(self.case, self.draft())["ready"])
