"""
خواندن متن چاپی صفحه مشخصات گذرنامه روی سرور خود اپ (تصمیم ۱۴ دسامبر ۲۰۲۶: خواندن مدارک روی سرور، فارسی فقط
برای صفحه اول چاپی و واضح گذرنامه).

چرا: در آزمون دفتر (۲۳ دسامبر) خواندن فارسی داخل مرورگر روی گذرنامه واقعی هیچ مقداری نداد. حالا مرورگر فقط دو
ردیف MRZ را می‌خواند (سریع و دقیق) و بعد از خواندن معتبر MRZ، سرور خودش تصویر ذخیره‌شده را با Tesseract
(برنامه نصب‌شده روی هاست، بدون سرویس بیرونی) می‌خواند. تصویر از سرور اپ بیرون نمی‌رود و متن خام ذخیره نمی‌شود؛
فقط مقدارهایی که passport_viz می‌پذیرد، و آن هم فقط به‌صورت پیشنهاد.

اگر Tesseract یا زبان فارسی روی هاست نباشد، یا خواندن خطا بدهد یا طول بکشد، None برمی‌گردد و جریان قبلی
(متن فرستاده‌شده از مرورگر، اگر باشد) سر جایش می‌ماند. خواندن MRZ هرگز به این بخش وابسته نیست.
"""

import logging
import os
import shutil
import subprocess
import tempfile

from django.conf import settings

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 40
TARGET_WIDTH = 2400
# بالای صفحه مشخصات (بالای دو ردیف MRZ)
TOP_FRACTION = 0.8
# ستون فارسی در سمت راست صفحه است؛ عکس و متن لاتین در سمت چپ
PERSIAN_COLUMN_FROM = 0.38
NARROW_COLUMN_FROM = 0.45

_available = None


def _tesseract():
    return getattr(settings, "TESSERACT_CMD", "") or shutil.which("tesseract")


def available():
    """آیا خواندن روی سرور روشن و Tesseract با زبان فارسی روی هاست هست؟ (نتیجه یک بار محاسبه می‌شود)"""
    global _available
    if not getattr(settings, "PASSPORT_SERVER_OCR", True):
        return False
    if _available is None:
        cmd = _tesseract()
        _available = False
        if cmd:
            try:
                out = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True, timeout=15,
                                     env=_env())
                langs = set((out.stdout + out.stderr).split())
                _available = "fas" in langs and "eng" in langs
            except (OSError, subprocess.SubprocessError):
                _available = False
    return _available


def _env():
    env = dict(os.environ)
    env["OMP_THREAD_LIMIT"] = "1"  # یک رشته برای هر خواندن؛ چند درخواست هم‌زمان سرور را قفل نمی‌کنند
    tessdata = getattr(settings, "TESSDATA_PREFIX", "")
    if tessdata:
        env["TESSDATA_PREFIX"] = tessdata
    return env


def _load_image(stored_file):
    from PIL import Image, ImageOps

    from . import preview

    if stored_file.is_pdf:
        image = preview.render_pdf_page_image(stored_file, 0, width=TARGET_WIDTH)
    else:
        with stored_file.working_file.open("rb") as fh:
            image = Image.open(fh)
            image.load()
        image = ImageOps.exif_transpose(image)
    return image.convert("L")


def _prepare(image, x_from):
    from PIL import Image, ImageOps

    w, h = image.size
    part = image.crop((int(w * x_from), 0, w, int(h * TOP_FRACTION)))
    scale = min(TARGET_WIDTH * (1 - x_from) / max(part.width, 1), 3.0)
    if abs(scale - 1) > 0.05:
        part = part.resize((max(1, int(part.width * scale)), max(1, int(part.height * scale))), Image.LANCZOS)
    return ImageOps.autocontrast(part, cutoff=1)


def _binary(image):
    # آستانه Otsu روی هیستوگرام؛ برای پس‌زمینه طرح‌دار گذرنامه
    hist = image.histogram()
    total = sum(hist)
    sum_all = sum(i * c for i, c in enumerate(hist))
    best, threshold, w_b, sum_b = -1.0, 128, 0, 0
    for i, count in enumerate(hist):
        w_b += count
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += i * count
        m_b, m_f = sum_b / w_b, (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best:
            best, threshold = between, i
    return image.point(lambda p: 255 if p > threshold else 0)


def _ocr(image, lang, psm="6", config=()):
    with tempfile.TemporaryDirectory(prefix="dastyar-ocr-") as tmp:
        path = os.path.join(tmp, "page.png")
        image.save(path)
        args = [_tesseract(), path, "stdout", "-l", lang, "--psm", psm]
        for item in config:
            args += ["-c", item]
        out = subprocess.run(
            args,
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS, env=_env(),
        )
        return (out.stdout or "")[:6000]


def read_printed(stored_file):
    """
    {"viz_latin": متن، "viz_persian": [پنج خواندن جداگانه]} یا None. متن خام فقط به passport_viz داده می‌شود و
    هیچ‌جا ذخیره یا ثبت نمی‌شود.
    """
    if not available():
        return None
    try:
        image = _load_image(stored_file)
        column = _prepare(image, PERSIAN_COLUMN_FROM)
        whole = _prepare(image, 0.0)
        from PIL import ImageFilter

        # پنج خواندن جداگانه برای رأی اکثریت در passport_viz (گذرنامه واقعی ۲۴ دسامبر: سه خواندن کافی نبود)
        narrow = _prepare(image, NARROW_COLUMN_FROM)
        persian = [
            _ocr(column, "fas"), _ocr(_binary(column), "fas"), _ocr(whole, "fas"),
            _ocr(narrow, "fas"), _ocr(column.filter(ImageFilter.SHARPEN), "fas"),
        ]
        latin = _ocr(whole, "eng")
        return {"viz_latin": latin, "viz_persian": persian}
    except Exception:  # خواندن کمکی است؛ هر خطا یعنی «بدون پیشنهاد»، نه شکست خواندن گذرنامه
        log.warning("server passport OCR failed", exc_info=False)
        return None


LICENCE_WHITELIST = "tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 #.,'-/"


def read_licence(stored_file):
    """
    چند خواندن جداگانه از گواهینامه روی سرور (برای رأی‌گیری در licence.vote)، یا [] اگر ممکن نباشد.
    متن خام فقط به licence.parse_licence_text داده می‌شود و هیچ‌جا ذخیره یا ثبت نمی‌شود.
    """
    if not available():
        return []
    try:
        from PIL import Image, ImageFilter

        image = _load_image(stored_file)
        whole = _prepare(image, 0.0)
        # نسخه نرم‌شده: طرح امنیتی ریز کارت (و موج عکس از صفحه) کمتر به حروف می‌چسبد
        soft = whole.filter(ImageFilter.GaussianBlur(2))
        soft = soft.resize((max(1, soft.width // 2), max(1, soft.height // 2)), Image.LANCZOS)
        cfg = (LICENCE_WHITELIST, "preserve_interword_spaces=1")
        return [
            _ocr(whole, "eng", "6", cfg),
            _ocr(whole, "eng", "4", cfg),
            _ocr(_binary(whole), "eng", "6", cfg),
            _ocr(soft, "eng", "6", cfg),
        ]
    except Exception:  # خواندن کمکی است؛ خطا یعنی فقط خواندن مرورگر می‌ماند
        log.warning("server licence OCR failed", exc_info=False)
        return []
