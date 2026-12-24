"""
خواندن اختیاری مدرک با هوش مصنوعی (Claude API) — تصمیم صاحب کار، ۲۴ دسامبر ۲۰۲۶.

وقتی خواندن رایگان روی سرور (Tesseract) فیلدهای فارسی گذرنامه یا نشانی گواهینامه را نمی‌خواند، مسئول دفتر می‌تواند
با دکمه «خواندن با هوش مصنوعی» همان تصویر را برای خواندن بفرستد.

قواعد:
- فقط با کلید حساب خود دفتر کار می‌کند (متغیر محیطی ANTHROPIC_API_KEY روی هاست). کلید هرگز در کد، پایگاه داده یا
  گزارش نمی‌آید. بدون کلید، دکمه دیده نمی‌شود و هیچ چیزی فرستاده نمی‌شود.
- فقط با کلیک صریح مسئول دفتر و فقط همان یک تصویر فرستاده می‌شود. هر خواندن هزینه دارد که از اعتبار همان حساب کم می‌شود.
- خروجی فقط پیشنهاد است و از همان کنترل‌های خواندن معمولی می‌گذرد: کد ملی با رقم کنترل، تاریخ تولد شمسی فقط اگر با
  تاریخ تولد MRZ بخواند، نشانی فقط اگر الگوی نشانی انتاریو را داشته باشد. هیچ مقداری بدون تأیید ذخیره نمی‌شود.
"""

import base64
import io
import logging

from django.conf import settings

log = logging.getLogger(__name__)

MAX_SIDE = 2000

PASSPORT_SCHEMA = {
    "type": "object",
    "properties": {
        "father_fa": {"type": "string"},
        "father_en": {"type": "string"},
        "birth_place_fa": {"type": "string"},
        "birth_date_shamsi": {"type": "string"},
        "birth_certificate_number": {"type": "string"},
        "national_id": {"type": "string"},
    },
    "required": ["father_fa", "father_en", "birth_place_fa", "birth_date_shamsi", "birth_certificate_number",
                 "national_id"],
    "additionalProperties": False,
}

LICENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "street": {"type": "string"},
        "unit": {"type": "string"},
        "city": {"type": "string"},
        "province": {"type": "string"},
        "postal_code": {"type": "string"},
    },
    "required": ["street", "unit", "city", "province", "postal_code"],
    "additionalProperties": False,
}

PASSPORT_PROMPT = (
    "This is the data page of an Iranian passport. Transcribe exactly what is printed for these fields. "
    "father_fa: the Persian father's name (نام پدر). father_en: the father's name in Latin letters, if printed. "
    "birth_place_fa: the Persian place of birth (محل تولد). birth_date_shamsi: the printed Persian (Solar Hijri) "
    "date of birth as YYYY/MM/DD with Latin digits. birth_certificate_number: شماره شناسنامه, Latin digits. "
    "national_id: کد ملی, 10 Latin digits without dashes. Write Persian text in Persian letters. "
    "If a field is not printed or you cannot read it with certainty, return an empty string for it. Never guess."
)

LICENCE_PROMPT = (
    "This is an Ontario driver's licence. Transcribe the printed mailing address exactly. "
    "street: house number and street as printed (no unit). unit: the unit or apartment number only if it is "
    "labelled (UNIT, APT, SUITE or #) or printed as UNIT-NUMBER before the house number; otherwise empty. "
    "city, province (two letters) and postal_code (format A1A 1A1). If a character is not legible, return an "
    "empty string for that field. Never guess."
)


def available():
    """دکمه فقط وقتی دیده می‌شود که خواندن با هوش مصنوعی روشن، کتابخانه نصب و کلید روی هاست تنظیم شده باشد."""
    if not getattr(settings, "AI_READING", False):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    import os

    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _image_b64(stored_file):
    from PIL import Image, ImageOps

    from . import preview

    if stored_file.is_pdf:
        image = preview.render_pdf_page_image(stored_file, 0, width=MAX_SIDE)
    else:
        with stored_file.working_file.open("rb") as fh:
            image = Image.open(fh)
            image.load()
        image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=90)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


class AiReadingError(Exception):
    """پیام فارسی قابل نمایش به مسئول دفتر."""


def _ask(stored_file, prompt, schema):
    import json

    import anthropic

    client = anthropic.Anthropic(timeout=90.0, max_retries=1)
    try:
        response = client.beta.messages.create(
            model=settings.AI_READING_MODEL,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image",
                     "source": {"type": "base64", "media_type": "image/jpeg", "data": _image_b64(stored_file)}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
    except anthropic.AuthenticationError:
        raise AiReadingError("کلید هوش مصنوعی پذیرفته نشد؛ کلید روی سرور را بررسی کنید.")
    except anthropic.PermissionDeniedError:
        raise AiReadingError("حساب هوش مصنوعی اجازه این کار را ندارد (شاید اعتبار تمام شده باشد).")
    except anthropic.RateLimitError:
        raise AiReadingError("سرویس هوش مصنوعی الان شلوغ است؛ چند دقیقه بعد دوباره امتحان کنید.")
    except anthropic.BadRequestError as exc:
        log.warning("AI reading rejected: %s", getattr(exc, "message", ""))
        if "credit" in str(getattr(exc, "message", "")).lower():
            raise AiReadingError("اعتبار حساب هوش مصنوعی تمام شده است.")
        raise AiReadingError("سرویس هوش مصنوعی این درخواست را نپذیرفت.")
    except anthropic.APIStatusError:
        raise AiReadingError("سرویس هوش مصنوعی خطا داد؛ کمی بعد دوباره امتحان کنید.")
    except anthropic.APIConnectionError:
        raise AiReadingError("اتصال به سرویس هوش مصنوعی برقرار نشد.")
    if response.stop_reason != "end_turn":
        raise AiReadingError("هوش مصنوعی نتیجه قابل استفاده‌ای نداد.")
    text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
    try:
        data = json.loads(text)
    except ValueError:
        raise AiReadingError("هوش مصنوعی نتیجه قابل استفاده‌ای نداد.")
    usage = {"model": response.model, "input_tokens": response.usage.input_tokens,
             "output_tokens": response.usage.output_tokens}
    return {k: (v.strip() if isinstance(v, str) else "") for k, v in data.items() if k in schema["properties"]}, usage


def read_passport(stored_file, mrz_birth_date=None):
    """
    خروجی: (مقدارهای پذیرفته‌شده با کلیدهای فرم ۰۰۱، مصرف). همان کنترل‌های passport_viz روی هر مقدار اجرا می‌شود.
    """
    from . import passport_viz

    raw, usage = _ask(stored_file, PASSPORT_PROMPT, PASSPORT_SCHEMA)
    values = {}
    father = passport_viz._persian_name(raw.get("father_fa", ""))
    if father:
        values["father"] = father
    father_en = passport_viz._latin_name(raw.get("father_en", "").upper())
    if father_en:
        values["father_en"] = father_en
    place = passport_viz._persian_name(raw.get("birth_place_fa", ""))
    if place:
        values["birth_place"] = place
    number = passport_viz._digits(raw.get("birth_certificate_number", ""), 1, 10)
    if number:
        values["birth_number"] = number
    nid = passport_viz._national_id(raw.get("national_id", ""))
    if nid:
        values["national_id"] = nid
    date = passport_viz._shamsi(raw.get("birth_date_shamsi", ""))
    if date and mrz_birth_date is not None:
        from dastyar.core import jalali

        y, m, d = jalali.gregorian_to_jalali(mrz_birth_date.year, mrz_birth_date.month, mrz_birth_date.day)
        if date == f"{y:04d}/{m:02d}/{d:02d}":
            values["birth_date"] = date
        else:
            usage["birth_date_mismatch"] = True
    return values, usage


def read_licence(stored_file):
    """خروجی: (LicenceResult پس از همان تحلیل و کنترل خواندن معمولی، مصرف)."""
    from . import licence

    raw, usage = _ask(stored_file, LICENCE_PROMPT, LICENCE_SCHEMA)
    street = raw.get("street", "")
    if raw.get("unit"):
        street = f"{street} UNIT {raw['unit']}"
    text = "\n".join([street, f"{raw.get('city', '')}, {raw.get('province', '')}, {raw.get('postal_code', '')}"])
    return licence.parse_licence_text(text), usage
