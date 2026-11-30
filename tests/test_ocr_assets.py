"""
فایل‌های موتور خواندن محلی (docs/cto-answers-13.md): از خود اپ سرو می‌شوند، سالم‌اند و هیچ آدرس بیرونی بارگذاری نمی‌شود.
"""

import hashlib
import re
from pathlib import Path

from django.test import SimpleTestCase

OCR_DIR = Path(__file__).resolve().parent.parent / "static" / "dastyar" / "ocr"


class VendoredEngineTests(SimpleTestCase):
    def test_every_file_matches_the_recorded_fingerprint(self):
        lines = (OCR_DIR / "SHA256SUMS").read_text().strip().splitlines()
        self.assertGreaterEqual(len(lines), 10)
        for line in lines:
            digest, name = line.split(None, 1)
            path = OCR_DIR / name.strip().lstrip("./")
            self.assertTrue(path.is_file(), name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, name)

    def test_all_three_core_variants_the_loader_may_request_exist(self):
        # Tesseract.js انتخاب می‌کند: relaxedsimd، simd یا ساده؛ نبودن هر کدام یعنی خراب‌شدن روی بعضی دستگاه‌ها
        for name in ("tesseract-core-relaxedsimd-lstm.wasm.js", "tesseract-core-simd-lstm.wasm.js",
                     "tesseract-core-lstm.wasm.js"):
            self.assertGreater((OCR_DIR / "core" / name).stat().st_size, 1_000_000, name)

    def test_language_data_and_pdf_reader_present_with_licences(self):
        self.assertGreater((OCR_DIR / "lang" / "eng.traineddata.gz").stat().st_size, 1_000_000)
        self.assertGreater((OCR_DIR / "lang" / "fas.traineddata.gz").stat().st_size, 100_000)
        for name in ("pdf.min.mjs", "pdf.worker.min.mjs"):
            self.assertTrue((OCR_DIR / "pdfjs" / name).is_file(), name)
        self.assertGreaterEqual(len(list((OCR_DIR / "licenses").iterdir())), 3)

    def test_core_version_matches_what_tesseractjs_requires(self):
        readme = (OCR_DIR / "README.md").read_text()
        self.assertIn("tesseract.js-core", readme)
        self.assertRegex(readme, r"`tesseract\.js-core`\s*\|\s*\*\*7\.0\.0\*\*")
