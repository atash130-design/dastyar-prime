"""
نمای متمرکز روی بخشی از تصویر مدرک (مثلاً بلوک اطلاعات گذرنامه کنار فیلدهای فرم).
برش روی سرور انجام می‌شود تا فقط همان ناحیه به مرورگر برسد و قابل آزمون باشد.
تصویر اصلی و تصویر کامل پرونده هرگز تغییر نمی‌کنند.
"""

import io

from django.core.exceptions import ValidationError

MIN_SIDE = 0.05  # کوچک‌ترین عرض و ارتفاع ناحیه (نسبی)
MAX_OUTPUT_SIDE = 2400


def normalize_region(region):
    """اعتبارسنجی ناحیه نسبی؛ خروجی: dict با چهار عدد گردشده. وگرنه ValidationError."""
    try:
        x, y, w, h = (float(region[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        raise ValidationError("ناحیه نامعتبر است.")
    if not all(v == v and abs(v) != float("inf") for v in (x, y, w, h)):
        raise ValidationError("ناحیه نامعتبر است.")
    if x < 0 or y < 0 or x > 1 or y > 1:
        raise ValidationError("ناحیه خارج از تصویر است.")
    w, h = min(w, 1 - x), min(h, 1 - y)  # از لبه تصویر بیرون نمی‌زند
    if w < MIN_SIDE or h < MIN_SIDE:
        raise ValidationError("ناحیه خیلی کوچک است.")
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def _source_image(stored_file):
    from PIL import Image, ImageOps

    from . import preview

    if stored_file.is_pdf:
        data = preview.render_pdf_page_png(stored_file, 0, width=MAX_OUTPUT_SIDE)
        im = Image.open(io.BytesIO(data))
    else:
        with stored_file.working_file.open("rb") as fh:
            im = Image.open(io.BytesIO(fh.read()))
    # چرخش EXIF همان چیزی است که مرورگر نشان می‌دهد؛ مختصات ناحیه روی همان تصویر کشیده شده است
    return ImageOps.exif_transpose(im).convert("RGB")


def crop_jpeg(stored_file, region):
    """برش ناحیه نسبی از تصویر مدرک. خروجی: (بایت‌های JPEG، (عرض، ارتفاع))."""
    from PIL import Image

    region = normalize_region(region)
    try:
        im = _source_image(stored_file)
    except ValidationError:
        raise
    except Exception:
        raise ValidationError("تصویر مدرک باز نشد.")
    width, height = im.size
    left, top = int(round(region["x"] * width)), int(round(region["y"] * height))
    right = min(width, max(left + 1, int(round((region["x"] + region["w"]) * width))))
    bottom = min(height, max(top + 1, int(round((region["y"] + region["h"]) * height))))
    out = im.crop((left, top, right, bottom))
    if max(out.size) > MAX_OUTPUT_SIDE:
        out.thumbnail((MAX_OUTPUT_SIDE, MAX_OUTPUT_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=90)
    return buf.getvalue(), out.size
