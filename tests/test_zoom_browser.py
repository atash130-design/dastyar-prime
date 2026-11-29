"""
رفتار واقعی نمایشگر زوم در مرورگر (Chromium) روی سرور زنده (docs/cto-answers-12.md):
زوم این ← دست (grab) و کشیدن؛ زوم اوت ← نمای کامل. اگر node یا playwright نباشد آزمون رد می‌شود (skip).
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from dastyar.cases import operations as cases
from dastyar.documents import operations as docs

from . import factories as f
from .test_info_block import jpeg, passport_image

SCRIPT = Path(__file__).resolve().parent / "browser" / "zoom_check.js"
PASSWORD = "x-Test-Pass-123"


class ZoomPanInTheRealBrowserTests(StaticLiveServerTestCase):
    # بعد از هر آزمون جنگو جدول‌ها را خالی می‌کند، از جمله ردیف خدمت‌هایی که مهاجرت ساخته؛ این داده را برمی‌گرداند
    serialized_rollback = True

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp(prefix="dastyar-zoom-")
        cls._override = override_settings(PRIVATE_MEDIA_ROOT=cls._media)
        cls._override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def measure(self):
        if shutil.which("node") is None:
            self.skipTest("node در دسترس نیست")
        office = f.office()
        member = f.responsible(office)
        case, _ = cases.open_case(member, f.customer(office), f.passport_service())
        att = docs.upload_document(
            member, case.documents.get(item__code="passport_bio_page"),
            SimpleUploadedFile("passport.jpg", jpeg(passport_image())),
        )
        case_url = reverse("case_detail", args=[case.pk]) + f"?tab=profile&view={att.pk}"
        env = {
            "BASE": self.live_server_url, "USERNAME_": member.user.username, "PASSWORD_": PASSWORD,
            "CASE_URL": case_url, "PATH": __import__("os").environ.get("PATH", ""),
            "NODE_PATH": __import__("os").environ.get("NODE_PATH", ""),
        }
        result = subprocess.run(["node", str(SCRIPT)], capture_output=True, text=True, timeout=120, env=env)
        if result.returncode == 3 or "NO_PLAYWRIGHT" in result.stdout or "NO_BROWSER" in result.stdout:
            self.skipTest("playwright یا مرورگر Chromium در دسترس نیست")
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def test_zoom_in_shows_the_hand_pan_works_and_zoom_out_returns_to_the_full_view(self):
        m = self.measure()
        fit, zoomed = m["fit"], m["zoomed"]

        # ۱) نمای کامل: چیزی برای کشیدن نیست؛ نه دست، نه زوم اوت
        self.assertEqual(fit["cursor"], "default")
        self.assertFalse(fit["zoomed"])
        self.assertTrue(fit["outDisabled"])
        self.assertTrue(fit["fitDisabled"])
        self.assertFalse(fit["handVisible"])
        self.assertEqual(fit["level"], "۱۰۰٪")
        iw, ih = fit["nw"] * fit["scale"], fit["nh"] * fit["scale"]
        self.assertLessEqual(iw, fit["W"] + 0.5)  # کل تصویر دیده می‌شود
        self.assertLessEqual(ih, fit["H"] + 0.5)
        self.assertAlmostEqual(fit["tx"], (fit["W"] - iw) / 2, delta=0.6)  # وسط
        self.assertAlmostEqual(fit["ty"], (fit["H"] - ih) / 2, delta=0.6)

        # ۲) زوم این: بزرگ‌تر می‌شود و آیکون دست (grab) فعال می‌شود
        self.assertAlmostEqual(zoomed["scale"] / fit["scale"], 1.25 ** 3, delta=0.01)
        self.assertEqual(zoomed["cursor"], "grab")
        self.assertTrue(zoomed["zoomed"])
        self.assertTrue(zoomed["handVisible"])  # راهنمای «تصویر را با دست بکشید»
        self.assertFalse(zoomed["outDisabled"])
        self.assertGreater(zoomed["nw"] * zoomed["scale"], zoomed["W"])  # بزرگ‌تر از قاب: بخش‌هایی دیده نمی‌شود

        # ۳) کشیدن با دست: هنگام کشیدن دست بسته (grabbing)، و تصویر واقعاً جابه‌جا می‌شود
        self.assertEqual(m["duringDrag"]["cursor"], "grabbing")
        self.assertTrue(m["duringDrag"]["grabbingClass"])
        self.assertEqual(m["afterDrag"]["cursor"], "grab")  # بعد از رها کردن، دست باز
        self.assertAlmostEqual(m["dragDelta"]["dx"], -90, delta=3)
        self.assertAlmostEqual(m["dragDelta"]["dy"], -40, delta=3)
        self.assertFalse(m["afterDrag"]["handVisible"])  # بعد از اولین کشیدن راهنما می‌رود
        self.assertAlmostEqual(m["afterDrag"]["scale"], zoomed["scale"], places=6)  # کشیدن زوم را عوض نمی‌کند

        # ۴) تصویر از قاب بیرون نمی‌رود، حتی با کشیدن بسیار زیاد به هر طرف
        for key in ("farRightDown", "farLeftUp"):
            z = m[key]
            iw, ih = z["nw"] * z["scale"], z["nh"] * z["scale"]
            self.assertLessEqual(z["tx"], 0.01, key)
            self.assertLessEqual(z["ty"], 0.01, key)
            self.assertGreaterEqual(z["tx"] + iw, z["W"] - 0.01, key)
            self.assertGreaterEqual(z["ty"] + ih, z["H"] - 0.01, key)
        self.assertAlmostEqual(m["farRightDown"]["tx"], 0, delta=0.01)  # لبه چپ تصویر به لبه قاب می‌رسد
        z = m["farLeftUp"]
        self.assertAlmostEqual(z["tx"], z["W"] - z["nw"] * z["scale"], delta=0.01)  # لبه راست

        # ۵) زوم اوت: به نمای کامل برمی‌گردد (دقیقاً همان مقیاس و وسط)، حتی بعد از کشیدن به گوشه
        back = m["backToFull"]
        self.assertAlmostEqual(back["scale"], fit["scale"], places=6)
        self.assertAlmostEqual(back["tx"], fit["tx"], delta=0.01)
        self.assertAlmostEqual(back["ty"], fit["ty"], delta=0.01)
        self.assertTrue(back["outDisabled"])
        self.assertEqual(back["cursor"], "default")
        self.assertEqual(back["level"], "۱۰۰٪")

        # ۵.۱) زوم اوت با صفحه‌کلید و Ctrl + چرخ هم از نمای کامل کوچک‌تر نمی‌شود
        for key in ("minusAtFull", "wheelOutAtFull"):
            self.assertAlmostEqual(m[key]["scale"], fit["scale"], places=6, msg=key)
            self.assertAlmostEqual(m[key]["tx"], fit["tx"], delta=0.01, msg=key)
            self.assertAlmostEqual(m[key]["ty"], fit["ty"], delta=0.01, msg=key)
            self.assertEqual(m[key]["level"], "۱۰۰٪", key)

        # ۶) در نمای کامل کشیدن چیزی را جابه‌جا نمی‌کند
        self.assertAlmostEqual(m["dragAtFull"]["tx"], fit["tx"], delta=0.01)
        self.assertAlmostEqual(m["dragAtFull"]["ty"], fit["ty"], delta=0.01)
        self.assertEqual(m["dragAtFull"]["cursor"], "default")

        # ۷) راه‌های دیگر زوم: Ctrl + چرخ، کلید +، کلید ۰ و «اندازه اولیه»
        self.assertGreater(m["ctrlWheelIn"]["scale"], fit["scale"] * 1.2)
        self.assertEqual(m["ctrlWheelIn"]["cursor"], "grab")
        self.assertGreater(m["keyPlus"]["scale"], m["ctrlWheelIn"]["scale"] * 1.2)
        for key in ("keyZero", "fitButton"):
            self.assertAlmostEqual(m[key]["scale"], fit["scale"], places=6, msg=key)
            self.assertAlmostEqual(m[key]["tx"], fit["tx"], delta=0.01, msg=key)
            self.assertEqual(m[key]["cursor"], "default", key)
