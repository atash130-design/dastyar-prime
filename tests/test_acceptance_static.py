"""
بررسی‌های خودکار پذیرش که به دادهٔ پایگاه داده نیاز ندارند.
A23: هیچ نام شخصی ثابتی در کد، قالب‌ها و فایل‌های رابط نیست (فقط عنوان نقش).
A24: فناوری مصوب: Python، Django، PostgreSQL؛ هیچ اتصال خارجی ثابت در کد اپ نیست.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR)
PERSONAL_NAMES = ("شعله", "آریا", "اکبرپور", "AKBARPOUR")
SCAN_DIRS = ("dastyar", "templates", "static/dastyar")
SKIP_PARTS = ("migrations", "__pycache__", "/ocr/", "/img/")
SUFFIXES = {".py", ".html", ".js", ".css", ".txt"}


def source_files():
    for d in SCAN_DIRS:
        for p in (ROOT / d).rglob("*"):
            if p.is_file() and p.suffix in SUFFIXES and not any(s in str(p) for s in SKIP_PARTS):
                yield p


class NoPersonalNamesTests(SimpleTestCase):
    def test_a23_no_fixed_personal_name_in_code_templates_or_interface_files(self):
        hits = []
        for p in source_files():
            text = p.read_text(encoding="utf-8", errors="ignore")
            hits += [f"{p.relative_to(ROOT)}: {n}" for n in PERSONAL_NAMES if n in text]
        self.assertEqual(hits, [])


class ApprovedTechnologyTests(SimpleTestCase):
    def test_a24_database_is_postgresql_and_framework_is_django(self):
        import django

        self.assertEqual(settings.DATABASES["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertGreaterEqual(django.VERSION[:2], (5, 2))

    def test_a24_no_hard_coded_external_service_calls_in_app_code(self):
        # مجاز: پیوند ثابت سامانه میخک در تنظیمات (برای کاربر). هر درخواست شبکه‌ای از سمت اپ ممنوع است.
        pattern = re.compile(r"\b(requests\.(get|post)|urllib\.request|httpx\.|http\.client|aiohttp)")
        hits = []
        for p in (ROOT / "dastyar").rglob("*.py"):
            if "__pycache__" in str(p):
                continue
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    hits.append(f"{p.relative_to(ROOT)}:{n}")
        self.assertEqual(hits, [])

    def test_a24_requirements_contain_only_approved_stack_without_cloud_sdks(self):
        text = (ROOT / "requirements.txt").read_text().lower()
        for banned in ("boto3", "google-api", "google-cloud", "openai", "pytesseract", "easyocr"):
            self.assertNotIn(banned, text)

    def test_a24_ai_reading_is_the_only_external_service_and_stays_in_one_module(self):
        # تصمیم صاحب کار (۲۴ دسامبر ۲۰۲۶): خواندن اختیاری با هوش مصنوعی، فقط با کلیک و کلید خود دفتر.
        # تنها سرویس بیرونی مجاز همین است و فقط از dastyar/documents/ai_reader.py صدا زده می‌شود.
        hits = []
        for p in (ROOT / "dastyar").rglob("*.py"):
            if "__pycache__" in str(p) or p.name == "ai_reader.py":
                continue
            if re.search(r"^\s*(import|from)\s+anthropic\b", p.read_text(encoding="utf-8"), re.M):
                hits.append(str(p.relative_to(ROOT)))
        self.assertEqual(hits, [])
