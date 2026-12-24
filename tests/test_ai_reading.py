"""
خواندن اختیاری با هوش مصنوعی. سرویس بیرونی هرگز در آزمون صدا زده نمی‌شود؛ پاسخ آن ساختگی است. همه داده‌ها خیالی‌اند.
"""

import json
import os
import shutil
import tempfile
from types import SimpleNamespace
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import ai_reader, passport_ocr
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentReading
from dastyar.passport_renewal import form001

from . import factories as f
from .test_info_block import jpeg, passport_image
from .test_reading import L1, L2


def fake_response(payload, stop="end_turn"):
    return SimpleNamespace(
        stop_reason=stop, model="claude-test",
        content=[SimpleNamespace(type="text", text=json.dumps(payload, ensure_ascii=False))],
        usage=SimpleNamespace(input_tokens=1500, output_tokens=120),
    )


class FakeClient:
    def __init__(self, response):
        self.calls = []
        create = mock.Mock(side_effect=lambda **kw: self.calls.append(kw) or response)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


PASSPORT_OK = {"father_fa": "رضا", "father_en": "REZA", "birth_place_fa": "تهران", "birth_date_shamsi": "1353/05/21",
               "birth_certificate_number": "4821", "national_id": "0010350829"}


@override_settings(AI_READING=True, AI_READING_MODEL="claude-test", PASSPORT_SERVER_OCR=False)
class AiReadingTests(TestCase):
    def setUp(self):
        media = tempfile.mkdtemp(prefix="dastyar-ai-")
        o = override_settings(PRIVATE_MEDIA_ROOT=media)
        o.enable()
        self.addCleanup(o.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        env = mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key-not-real"})
        env.start()
        self.addCleanup(env.stop)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.passport = docs.upload_document(
            self.resp, self.case.documents.get(item__code="passport_bio_page"),
            SimpleUploadedFile("p.jpg", jpeg(passport_image())),
        )
        self.client.force_login(self.resp.user)

    def read_mrz(self):
        url = reverse("form001_reading", args=[self.case.pk, self.passport.pk])
        self.client.post(url, json.dumps({"line1": L1, "line2": L2}), content_type="application/json")

    def ai(self, attachment, payload, stop="end_turn"):
        fake = FakeClient(fake_response(payload, stop))
        with mock.patch("anthropic.Anthropic", return_value=fake):
            r = self.client.post(reverse("form001_ai_reading", args=[self.case.pk, attachment.pk]))
        return r, fake

    def test_passport_values_become_unconfirmed_suggestions(self):
        self.read_mrz()
        r, fake = self.ai(self.passport, PASSPORT_OK)
        self.assertEqual(r.status_code, 302)
        sent = fake.calls[0]
        self.assertEqual(sent["model"], "claude-test")
        self.assertEqual(sent["messages"][0]["content"][0]["type"], "image")
        self.assertEqual(sent["output_config"]["format"]["type"], "json_schema")
        viz = DocumentReading.objects.filter(kind="mrz").latest("created_at").data["viz"]
        self.assertEqual(viz, {"father": "رضا", "father_en": "REZA", "birth_place": "تهران", "birth_date": "1353/05/21",
                               "birth_number": "4821", "national_id": "0010350829"})
        sug = form001.suggest(self.case, {})
        self.assertEqual(sug["father"]["value"], "رضا")
        self.assertEqual(sug["national_id"]["value"], "0010350829")

    def test_wrong_check_digit_and_date_not_matching_the_mrz_are_dropped(self):
        self.read_mrz()
        bad = {**PASSPORT_OK, "national_id": "0010350820", "birth_date_shamsi": "1353/05/22"}
        self.ai(self.passport, bad)
        viz = DocumentReading.objects.filter(kind="mrz").latest("created_at").data["viz"]
        self.assertNotIn("national_id", viz)
        self.assertNotIn("birth_date", viz)
        self.assertEqual(viz["father"], "رضا")

    def test_passport_needs_a_valid_mrz_reading_first(self):
        r, fake = self.ai(self.passport, PASSPORT_OK)
        self.assertEqual(fake.calls, [])
        self.assertFalse(DocumentReading.objects.exists())

    def test_unusable_answer_saves_nothing(self):
        self.read_mrz()
        before = DocumentReading.objects.count()
        self.ai(self.passport, PASSPORT_OK, stop="refusal")
        self.assertEqual(DocumentReading.objects.count(), before)

    def test_licence_address_goes_through_the_normal_address_checks(self):
        lic = docs.upload_document(self.resp, self.case.documents.get(item__code="photo_id"),
                                   SimpleUploadedFile("l.jpg", jpeg(passport_image())))
        self.ai(lic, {"street": "77 SAMPLE VALLEY LANE", "unit": "", "city": "MARKHAM", "province": "ON",
                      "postal_code": "L3R 1A1"})
        reading = DocumentReading.objects.get(kind="licence")
        self.assertTrue(reading.valid)
        self.assertEqual((reading.data["address"], reading.data["city"], reading.data["postal"]),
                         ("77 SAMPLE VALLEY LANE", "MARKHAM", "L3R 1A1"))
        self.assertTrue(form001.suggest(self.case, {})["address"]["needs_review"])

    def test_no_key_means_no_button_and_no_call(self):
        self.read_mrz()
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            self.assertFalse(ai_reader.available())
            page = self.client.get(reverse("case_detail", args=[self.case.pk]) + f"?tab=profile&view={self.passport.pk}")
            self.assertNotContains(page, "خواندن با هوش مصنوعی")
            r, fake = self.ai(self.passport, PASSPORT_OK)
        self.assertEqual(fake.calls, [])

    def test_button_shows_with_a_key_after_a_valid_mrz_reading(self):
        self.read_mrz()
        page = self.client.get(reverse("case_detail", args=[self.case.pk]) + f"?tab=profile&view={self.passport.pk}")
        self.assertContains(page, "خواندن با هوش مصنوعی")

    def test_other_office_cannot_trigger_a_reading(self):
        other = f.responsible(f.office())
        self.client.force_login(other.user)
        r, fake = self.ai(self.passport, PASSPORT_OK)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(fake.calls, [])

    def test_key_is_never_stored_and_usage_is_logged(self):
        from dastyar.core.models import ActionLog

        self.read_mrz()
        self.ai(self.passport, PASSPORT_OK)
        log = ActionLog.objects.get(action="documents.ai_read")
        self.assertEqual((log.details["input_tokens"], log.details["output_tokens"]), (1500, 120))
        dump = json.dumps([list(DocumentReading.objects.values("data", "client_info")),
                           list(ActionLog.objects.values("details"))], ensure_ascii=False, default=str)
        self.assertNotIn("test-key-not-real", dump)

    def test_server_ocr_setting_does_not_affect_ai(self):
        self.assertFalse(passport_ocr.available())
        self.read_mrz()
        self.ai(self.passport, PASSPORT_OK)
        self.assertEqual(DocumentReading.objects.filter(kind="mrz").latest("created_at").data["viz_source"], "ai")
