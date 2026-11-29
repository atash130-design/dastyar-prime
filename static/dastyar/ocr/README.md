# موتور خواندن محلی مدارک (OCR) — فایل‌های سروشده از خود اپ

طبق `docs/cto-answers-13.md`: خواندن روی دستگاه کاربر، داخل مرورگر انجام می‌شود؛ تصویر برای خواندن از مرورگر بیرون نمی‌رود
و هیچ فایلی از CDN یا سرویس بیرونی بارگذاری نمی‌شود. همه فایل‌ها از همین پوشه سرو می‌شوند.

| فایل | منبع (npm) | نسخه | مجوز |
|---|---|---|---|
| `tesseract.min.js`، `worker.min.js` | `tesseract.js` (پوشه `dist`) | 7.0.0 | Apache-2.0 |
| `core/*.wasm.js` (سه نوع: relaxedsimd، simd، ساده؛ فقط LSTM) | `tesseract.js-core` | **7.0.0** | Apache-2.0 |
| `lang/eng.traineddata.gz` | `@tesseract.js-data/eng` (`4.0.0_best_int`) | 1.0.0 | MIT (داده Tesseract، Apache-2.0) |
| `lang/fas.traineddata.gz` | `@tesseract.js-data/fas` (`4.0.0_best_int`) | 1.0.0 | MIT (داده Tesseract، Apache-2.0) |
| `pdfjs/pdf.min.mjs`، `pdfjs/pdf.worker.min.mjs` | `pdfjs-dist` (پوشه `build`) | 6.5.438 | Apache-2.0 |

مجوزها در `licenses/` هستند. اثر انگشت همه فایل‌ها در `SHA256SUMS`؛ آزمون `tests/test_ocr_assets.py` آن را کنترل می‌کند.

## هشدارها

- **نسخه هسته باید با نسخه Tesseract.js بخواند.** Tesseract.js 7.0.0 هسته `^7.0.0` می‌خواهد، ولی برچسب `latest` در npm
  هنوز به 6.1.2 اشاره می‌کند (هسته 6 فایل `relaxedsimd` را ندارد و روی مرورگرهای تازه خواندن خراب می‌شود).
  نسخه را صریح بگیرید: `npm pack tesseract.js-core@7.0.0`.
- **پیش‌فرض Tesseract.js همه چیز را از CDN (jsdelivr) می‌گیرد** (worker، هسته، داده زبان). کد اپ (`static/dastyar/ocr-reader.js`)
  هر سه مسیر را به همین پوشه تغییر می‌دهد و آزمون مرورگر هر درخواست شبکه را می‌شمارد تا فقط به خود اپ برود.
- فایل‌های `.mjs` باید با نوع `text/javascript` سرو شوند (تنظیم میزبان هنوز تعیین نشده).
- داده زبان فارسی (`fas`) فراهم است ولی در فاز اول استفاده نمی‌شود (فقط MRZ و متن لاتین)؛ طبق جواب CTO فارسی فقط
  می‌تواند پیشنهاد کمکی با اطمینان پایین بدهد و هیچ‌وقت بدون تأیید ذخیره نمی‌شود.

## به‌روزرسانی

در پوشه‌ای جدا و بدون اجرای اسکریپت: `npm pack <بسته>@<نسخه> --ignore-scripts`، استخراج، کپی فایل‌ها، سپس
`sha256sum` و به‌روزرسانی `SHA256SUMS` و این جدول.
