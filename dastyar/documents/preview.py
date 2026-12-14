"""
پیش‌نمایش تصویری صفحات PDF داخل اپ، بدون وابستگی به افزونه PDF مرورگر (چک‌لیست بند ۲۳).
ابزار مصوب: pypdfium2 + Pillow. پردازش کاملاً محلی روی سرور خود اپ انجام می‌شود.
"""

import io

from django.core.exceptions import ValidationError

from dastyar.core.pdfium_lock import PDFIUM_LOCK

MAX_PREVIEW_PAGES = 50


def _open_pdf(stored_file):
    """فقط زیر PDFIUM_LOCK صدا زده شود (pdfium هم‌زمان ایمن نیست)."""
    import pypdfium2 as pdfium

    with stored_file.file.open("rb") as fh:
        data = fh.read()
    try:
        return pdfium.PdfDocument(data)
    except Exception:
        raise ValidationError("این PDF باز نشد؛ ممکن است خراب یا رمزدار باشد.")


def page_count(stored_file):
    if not stored_file.is_pdf:
        return 1
    with PDFIUM_LOCK:
        pdf = _open_pdf(stored_file)
        try:
            return min(len(pdf), MAX_PREVIEW_PAGES)
        finally:
            pdf.close()


def render_pdf_page_image(stored_file, page_index, width=1100):
    """تصویر Pillow یک صفحه؛ باز کردن و رندر زیر قفل، بقیه کار بیرون از آن."""
    with PDFIUM_LOCK:
        pdf = _open_pdf(stored_file)
        try:
            if page_index < 0 or page_index >= min(len(pdf), MAX_PREVIEW_PAGES):
                raise ValidationError("این صفحه وجود ندارد.")
            page = pdf[page_index]
            scale = width / page.get_width()
            return page.render(scale=scale).to_pil()
        finally:
            pdf.close()


def render_pdf_page_png(stored_file, page_index, width=1100):
    image = render_pdf_page_image(stored_file, page_index, width)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
