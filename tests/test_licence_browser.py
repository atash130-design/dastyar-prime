"""
خواندن نشانی گواهینامه انتاریو با Tesseract.js در Chromium واقعی.
گواهینامه ساختگی: متن خیالی روی تصویر رسم می‌شود؛ هیچ مدرک واقعی در کار نیست. آزمون روی مدرک واقعی فقط در دفتر است.
"""

import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image, ImageDraw, ImageFont

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs
from dastyar.documents.models import DocumentReading

from . import factories as f

SCRIPT = Path(__file__).resolve().parent / "browser" / "licence_check.js"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
LINES = ("DRIVER'S LICENCE", "RAD,SAMPLE", "123 EXAMPLE AVE UNIT 4", "TORONTO ON M5V 2T6", "DOB 1985/03/01")


def licence_image(lines=LINES):
    im = Image.new("RGB", (1500, 900), (238, 242, 246))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 120, 360, 520], fill=(160, 170, 190))
    font = ImageFont.truetype(FONT, 46)
    for i, line in enumerate(lines):
        d.text((420, 120 + i * 90), line, fill=(20, 20, 30), font=font)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


class LicenceInTheRealBrowserTests(StaticLiveServerTestCase):
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp(prefix="dastyar-licence-b-")
        cls._override = override_settings(PRIVATE_MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def run_scenario(self, image):
        if shutil.which("node") is None:
            self.skipTest("node در دسترس نیست")
        office = f.office(title="دفتر آزمایش گواهینامه")
        member = f.responsible(office)
        customer = f.customer(office, "RAD", "راد")
        case, _ = cases.open_case(member, customer, f.passport_service())
        docs.upload_document(member, case.documents.get(item__code="photo_id"), SimpleUploadedFile("licence.jpg", image))
        env = dict(os.environ)
        env.update({"BASE": self.live_server_url, "USERNAME_": member.user.username, "PASSWORD_": "x-Test-Pass-123",
                    "CASE_URL": reverse("case_detail", args=[case.pk]) + "?tab=profile"})
        result = subprocess.run(["node", str(SCRIPT)], capture_output=True, text=True, timeout=330, env=env)
        if result.returncode == 3 or "NO_PLAYWRIGHT" in result.stdout or "NO_BROWSER" in result.stdout:
            self.skipTest("playwright یا مرورگر Chromium در دسترس نیست")
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout.strip().splitlines()[-1]), case

    def test_reads_the_address_in_the_browser_and_only_offers_suggestions(self):
        out, case = self.run_scenario(licence_image())
        self.assertFalse(out["engineLoadedBeforeClick"])
        self.assertIn("✓ نشانی خوانده شد", out["status"], out["status"])
        reading = DocumentReading.objects.get(case=case, kind="licence")
        self.assertTrue(reading.valid, reading.data)
        self.assertEqual((reading.data["address"], reading.data["unit"], reading.data["city"], reading.data["postal"]),
                         ("123 EXAMPLE AVE", "4", "TORONTO", "M5V 2T6"))
        after = out["after"]
        self.assertEqual((after["address"]["value"], after["city"]["value"], after["postal"]["value"]),
                         ("123 EXAMPLE AVE", "TORONTO", "M5V 2T6"))
        self.assertIn("is-suggested", after["address"]["cls"])
        self.assertFalse(hasattr(case, "form001") and case.form001.address)  # ذخیره‌نشده تا تأیید
        # هیچ درخواست بیرونی و هیچ بارگذاری تصویر
        app_host = urlparse(self.live_server_url).netloc
        for r in out["requests"]:
            if not r["url"].startswith(("data:", "blob:")):
                self.assertEqual(urlparse(r["url"]).netloc, app_host, r["url"])
        for r in out["requests"]:
            if r["method"] == "POST" and "/licence/" in r["url"]:
                self.assertLess(r["postLen"], 3000)
        self.assertFalse(out["consoleErrors"], out["consoleErrors"])

    def test_image_without_an_address_offers_nothing(self):
        out, case = self.run_scenario(licence_image(lines=("DRIVER'S LICENCE", "RAD,SAMPLE", "DOB 1985/03/01")))
        self.assertNotIn("✓", out["status"])
        self.assertFalse(DocumentReading.objects.filter(case=case, kind="licence", valid=True).exists())
