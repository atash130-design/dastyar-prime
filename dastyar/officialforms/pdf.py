"""
زیرساخت مشترک تولید PDF فرم‌های رسمی (ابزار مصوب CTO):
reportlab برای لایه متن، pypdf برای ادغام با قالب خالی رسمی، pypdfium2 برای پیش‌نمایش تصویری،
arabic_reshaper و python-bidi برای متن فارسی. همه پردازش‌ها محلی است.
"""

import hashlib
import io
from pathlib import Path

from django.core.exceptions import ValidationError

FONT_DIR = Path(__file__).resolve().parent / "fonts"
FA_FONT = "Vazirmatn"
FA_FONT_BOLD = "Vazirmatn-Bold"
LATIN_FONT = "Helvetica"
LATIN_FONT_BOLD = "Helvetica-Bold"

_fonts_ready = False


def ensure_fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont(FA_FONT, str(FONT_DIR / "Vazirmatn-Regular.ttf")))
    pdfmetrics.registerFont(TTFont(FA_FONT_BOLD, str(FONT_DIR / "Vazirmatn-Bold.ttf")))
    _fonts_ready = True


_DIGIT_CHARS = frozenset("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")


def has_rtl(text):
    """آیا متن حرف راست‌به‌چپ دارد؟ ارقام فارسی حرف نیستند: شماره‌ها چپ‌به‌راست و چپ‌چین می‌مانند."""
    return any(
        (0x0600 <= ord(ch) <= 0x06FF or 0xFB50 <= ord(ch) <= 0xFEFF) and ch not in _DIGIT_CHARS for ch in text
    )


def visual(text):
    """شکل‌دهی و ترتیب نمایشی متن فارسی برای نوشتن چپ‌به‌راست در PDF."""
    if not has_rtl(text):
        return text
    import arabic_reshaper
    from bidi.algorithm import get_display

    return get_display(arabic_reshaper.reshape(text))


def text_width(text, font, size):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return stringWidth(visual(text), font, size)


def fit_size(text, font, size, max_width, min_size=6.0):
    """بزرگ‌ترین اندازه‌ای که متن در عرض مجاز جا شود؛ اگر حتی با کوچک‌ترین اندازه جا نشود None."""
    s = size
    while s >= min_size:
        if text_width(text, font, s) <= max_width:
            return s
        s -= 0.5
    return None


def wrap_lines(text, font, size, max_width):
    """شکستن متن به چند خط بر اساس کلمه."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if text_width(trial, font, size) <= max_width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_template(path, expected_sha256):
    """قالب رسمی باید دقیقاً همان فایل تأییدشده باشد؛ در غیر این صورت فرم ساخته نمی‌شود (بند ۵۸ معماری ۸.۲)."""
    path = Path(path)
    if not path.exists():
        raise ValidationError("قالب رسمی فرم پیدا نشد؛ فرم بدون قالب رسمی ساخته نمی‌شود.")
    if file_sha256(path) != expected_sha256:
        raise ValidationError("قالب رسمی فرم با نسخه تأییدشده یکی نیست یا خراب است؛ فرم ساخته نمی‌شود.")
    return path


def merge_overlay(template_path, overlay_pdf_bytes):
    """لایه متن را روی صفحه اول قالب خالی رسمی می‌گذارد."""
    from pypdf import PdfReader, PdfWriter

    template = PdfReader(str(template_path))
    overlay = PdfReader(io.BytesIO(overlay_pdf_bytes))
    page = template.pages[0]
    page.merge_page(overlay.pages[0])
    writer = PdfWriter()
    writer.add_page(page)
    # چاپ با مقیاس ۱۰۰٪: به نمایشگر PDF می‌گوید اندازه را تغییر ندهد (چک‌لیست بند ۴۶).
    from pypdf.generic import DictionaryObject, NameObject

    writer._root_object[NameObject("/ViewerPreferences")] = DictionaryObject(
        {NameObject("/PrintScaling"): NameObject("/None")}
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def render_png(pdf_bytes, width=1100, page_index=0):
    import pypdfium2 as pdfium

    from dastyar.core.pdfium_lock import PDFIUM_LOCK

    with PDFIUM_LOCK:  # pdfium هم‌زمان ایمن نیست
        pdf = pdfium.PdfDocument(pdf_bytes)
        try:
            page = pdf[page_index]
            image = page.render(scale=width / page.get_width()).to_pil()
        finally:
            pdf.close()
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
