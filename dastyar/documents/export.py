"""
خروجی JPG مدارک برای بارگذاری در میخک (چک‌لیست ۲۱؛ معماری ۷): هر صفحه یک JPG کمتر از ۳۰۰ کیلوبایت.
اصل مدرک دست‌نخورده می‌ماند؛ فقط نسخه جدید ساخته می‌شود. ابزار مصوب: pypdfium2 + Pillow، کاملاً محلی.
"""

import io

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps

from . import preview

# زیر ۳۰۰ کیلوبایت به هر دو معنا (۳۰۰٬۰۰۰ و ۳۰۰×۱۰۲۴ بایت)
MAX_BYTES = 299_000
START_LONG_EDGE = 2000
MIN_LONG_EDGE = 500
QUALITIES = (88, 80, 72, 64, 56, 48, 40)


def _to_rgb(image):
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        return background
    return image.convert("RGB")


def compress_to_jpeg(image, max_bytes=MAX_BYTES):
    """بزرگ‌ترین اندازه و کیفیتی که زیر سقف حجم می‌ماند؛ اگر نشد خطای روشن."""
    image = _to_rgb(ImageOps.exif_transpose(image))
    long_edge = max(image.size)
    edge = min(long_edge, START_LONG_EDGE)
    while True:
        scale = edge / long_edge
        work = image if scale >= 1 else image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)
        for quality in QUALITIES:
            out = io.BytesIO()
            work.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            if out.tell() <= max_bytes:
                return out.getvalue()
        if edge <= MIN_LONG_EDGE:
            raise ValidationError("این صفحه با حجم کمتر از ۳۰۰ کیلوبایت و کیفیت قابل‌قبول ذخیره نمی‌شود.")
        edge = max(MIN_LONG_EDGE, int(edge * 0.85))


def pages_as_jpeg(stored_file):
    """فهرست (شماره صفحه، بایت‌های JPG) برای یک فایل: تصویر ← یک صفحه؛ PDF ← هر صفحه جدا."""
    if stored_file.is_pdf:
        count = preview.page_count(stored_file)
        pdf = preview._open_pdf(stored_file)
        try:
            out = []
            for i in range(count):
                page = pdf[i]
                image = page.render(scale=START_LONG_EDGE / max(page.get_width(), page.get_height())).to_pil()
                out.append((i + 1, compress_to_jpeg(image)))
            return out
        finally:
            pdf.close()
    with stored_file.working_file.open("rb") as fh:
        try:
            image = Image.open(fh)
            image.load()
        except Exception:
            raise ValidationError("این تصویر باز نشد.")
    return [(1, compress_to_jpeg(image))]


def jpg_name(display_name, page, total):
    """نام خروجی: همان نام مدرک با پسوند jpg؛ برای PDF چندصفحه‌ای شماره صفحه اضافه می‌شود."""
    base = display_name.rsplit(".", 1)[0] if "." in display_name else display_name
    if total > 1:
        base += f" - صفحه {page}"
    return base + ".jpg"
