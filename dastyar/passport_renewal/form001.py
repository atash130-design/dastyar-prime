"""
قواعد فرم ۰۰۱ (صفحه اول، قالب ۲۰۲۲) — چک‌لیست بندهای ۳۴ تا ۴۶، ۷۰ تا ۷۶ و ۱۰۱.

- پیشنهادها هرگز پاسخ موجود را عوض نمی‌کنند؛ اختلاف‌ها برای انتخاب نمایش داده می‌شوند.
- هیچ تیکی حدس زده نمی‌شود؛ تابعیت خارجی و پناهندگی پیشنهاد ندارند.
- تاریخ‌ها شمسی‌اند و همان‌طور که وارد شده‌اند ذخیره و چاپ می‌شوند؛ تبدیل خودکار انجام نمی‌شود.
"""

import re
from datetime import date

from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.utils import timezone

from dastyar.core import jalali
from dastyar.core.digits import to_latin, to_persian
from dastyar.customers.validators import is_valid_national_id, normalize_digits
from dastyar.officialforms.registry import FieldSpec, FormDefinition, register

from . import borders
from .models import Education, Gender, Military, PERMANENT_TYPES, ResidenceType, YesNo

FORM_CODE = "form-001"

SECTIONS = (
    ("identity", "مشخصات فردی", "مطابق شناسنامه و کارت ملی"),
    ("contact", "نشانی و راه‌های تماس", "نشانی پستی با حروف انگلیسی؛ صندوق پستی پذیرفته نیست"),
    ("residence", "اقامت و تابعیت", "فقط پاسخ صریح روی فرم علامت می‌خورد"),
    ("extra", "تحصیلات و اطلاعات تکمیلی", "تاریخ‌ها شمسی وارد شوند، مثل ۱۴۰۲/۰۶/۱۵"),
)

FIELDS = (
    FieldSpec("first_name", "نام", "identity"),
    FieldSpec("last_name", "نام خانوادگی", "identity"),
    FieldSpec("first_en", "Name (انگلیسی)", "identity", ltr=True),
    FieldSpec("last_en", "Last Name (انگلیسی)", "identity", ltr=True),
    FieldSpec("father", "نام پدر", "identity"),
    FieldSpec("father_en", "Father's Name (انگلیسی)", "identity", ltr=True),
    FieldSpec("national_id", "کد ملی", "identity", ltr=True, numeric=True),
    FieldSpec("birth_number", "شماره شناسنامه", "identity", ltr=True, numeric=True),
    FieldSpec("birth_date", "تاریخ تولد (شمسی)", "identity", ltr=True, help="سال/ماه/روز، مثل ۱۳۶۵/۰۴/۲۱. تاریخ تولد را ذخیره و بررسی کنید؛ برای متقاضی زیر ۱۸ سال، نام کامل یکی از والدین درخواست می‌شود.", numeric=True),
    FieldSpec("parent_declarant_name", "نام و نام خانوادگی یکی از والدین", "identity",
              help="برای متقاضی زیر ۱۸ سال، نام کامل والدی را بنویسید که فرم را امضا می‌کند."),
    FieldSpec("birth_place", "محل تولد", "identity"),
    FieldSpec("issue_place", "محل صدور", "identity"),
    FieldSpec("gender", "جنسیت", "identity", choices=Gender.choices),
    FieldSpec("address", "Street Address", "contact", ltr=True),
    FieldSpec("unit", "Apt/Unit #", "contact", required=False, ltr=True),
    FieldSpec("city", "City", "contact", ltr=True),
    FieldSpec("province", "State / Province", "contact", ltr=True),
    FieldSpec("postal", "Zip / Postal code", "contact", ltr=True),
    FieldSpec("phone", "Cell Phone", "contact", ltr=True),
    FieldSpec("home_phone", "Home Phone", "contact", required=False, ltr=True),
    FieldSpec("email", "Email", "contact", ltr=True),
    FieldSpec("residence_type", "نوع اقامت", "residence", choices=ResidenceType.choices),
    FieldSpec("residence_other", "توضیح اقامت (غیره)", "residence"),
    FieldSpec("residence_basis", "اخذ اقامت از طریق", "residence"),
    FieldSpec("foreign_citizen", "دارای تابعیت خارجی", "residence", choices=YesNo.choices),
    FieldSpec("asylum", "پناهنده", "residence", choices=YesNo.choices),
    FieldSpec("asylum_reason", "دلیل و نحوه اخذ پناهندگی", "residence", long=True),
    FieldSpec("education", "آخرین مدرک تحصیلی", "extra", choices=Education.choices),
    FieldSpec("military", "وضعیت مشمولیت (آقایان)", "extra", choices=Military.choices),
    FieldSpec("last_exit_date", "تاریخ آخرین خروج از ایران (شمسی)", "extra", ltr=True,
              help="دستی؛ اگر چند مهر هست، آخرین مهر قرمز خروج (مهر آبی نه)", numeric=True),
    FieldSpec("last_exit_border", "آخرین مرز خروج از ایران", "extra"),
    FieldSpec("last_exit_border_other", "نام مرز (سایر)", "extra"),
    FieldSpec("form_date", "تاریخ فرم (شمسی)", "extra", ltr=True, numeric=True),
)

FIELD_KEYS = tuple(f.key for f in FIELDS)
SHAMSI_FIELDS = ("birth_date", "last_exit_date", "form_date")
LATIN_NAME_FIELDS = ("first_en", "last_en", "father_en")
LATIN_BOX_COUNT = 20  # تعداد خانه‌های هر ردیف نام لاتین در قالب ۲۰۲۲
# نام بلندتر از ۲۰ حرف با فاصله کمتر بین حرف‌ها نوشته می‌شود (دستور صاحب کار)؛ سقف فنی خوانایی:
LATIN_MAX_LETTERS = 45


def is_minor(data, today=None):
    """True if under 18, False if adult, None if no valid date is available."""
    today = today or timezone.localdate()
    parts = parse_shamsi(data.get("birth_date") or "")
    if not parts or not 1280 <= parts[0] <= 1600 or not jalali.is_valid_jalali(*parts):
        return None
    birth = date(*jalali.jalali_to_gregorian(*parts))
    if birth > today:
        return None
    age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    return age < 18


def visible_fields(data):
    """فیلدهای شرطی (بند ۳۷). فیلد پنهان مقدارش حفظ می‌شود ولی در فرم و نسخه نمی‌آید."""
    hidden = set()
    if is_minor(data) is not True:
        hidden.add("parent_declarant_name")
    if data.get("gender") != Gender.MALE:
        hidden.add("military")
    if data.get("residence_type") != ResidenceType.OTHER:
        hidden.add("residence_other")
    if data.get("residence_type") not in PERMANENT_TYPES:
        hidden.add("residence_basis")
    if data.get("asylum") != YesNo.YES:
        hidden.add("asylum_reason")
    if data.get("last_exit_border") != borders.OTHER:
        hidden.add("last_exit_border_other")
    return [k for k in FIELD_KEYS if k not in hidden]


# ---------- نرمال‌سازی ----------

_SHAMSI = re.compile(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})$")
_LATIN_NAME = re.compile(r"^[A-Z][A-Z' \-]*$")
_CA_POSTAL = re.compile(r"^[A-Z]\d[A-Z] ?\d[A-Z]\d$")
_US_ZIP = re.compile(r"^\d{5}(-\d{4})?$")
_PO_BOX = re.compile(r"\b(P\.?\s*O\.?\s*BOX|POST\s+OFFICE\s+BOX|صندوق\s*پستی)\b", re.I)


def parse_shamsi(value):
    m = _SHAMSI.match(normalize_digits(value).replace(" ", ""))
    if not m:
        return None
    return tuple(int(x) for x in m.groups())


NUMERIC_FIELDS = tuple(f.key for f in FIELDS if f.numeric)
# شماره‌های تماسی (نشانی + تلفن) همیشه لاتین‌اند، هم در اپ هم روی فرم چاپی (قانون نهایی، دور ششم):
# کپی و شماره‌گیری می‌شوند و فرمت پست کانادا لاتین است. ورودی فارسی هنگام ذخیره به لاتین تبدیل می‌شود.
# عددهای خواندنی و چک‌کردنی (کد ملی، تاریخ‌ها، شماره شناسنامه) فارسی نمایش داده می‌شوند.
LATIN_DIGIT_FIELDS = ("address", "unit", "city", "province", "postal", "phone", "home_phone")


def display_value(key, value):
    """مقدار برای نمایش به صاحب کار: فیلدهای عددی با ارقام فارسی؛ ذخیره همیشه لاتین است."""
    value = "" if value is None else str(value)
    return to_persian(value) if key in NUMERIC_FIELDS else value


def normalize(key, value):
    value = (value or "").strip()
    if key in NUMERIC_FIELDS or key in LATIN_DIGIT_FIELDS:
        value = to_latin(value).strip()  # ورودی فارسی یا عربی یا لاتین ← ذخیره لاتین
    if key in LATIN_NAME_FIELDS:
        return re.sub(r"\s+", " ", value).upper()
    if key in ("national_id", "birth_number"):
        return normalize_digits(value).replace(" ", "")
    if key in SHAMSI_FIELDS:
        parts = parse_shamsi(value)
        return f"{parts[0]:04d}/{parts[1]:02d}/{parts[2]:02d}" if parts else normalize_digits(value)
    if key == "postal":
        return re.sub(r"\s+", " ", value.upper())
    if key in ("phone", "home_phone"):
        return normalize_digits(value)
    if key == "email":
        return value.lower()
    return value


def corrected_postal(value):
    """اصلاح O به ۰ و I به ۱ در جایگاه عددی کد پستی کانادا (بند ۳۱)."""
    compact = value.replace(" ", "").upper()
    if len(compact) != 6:
        return None
    chars = list(compact)
    for i in (1, 3, 5):
        chars[i] = {"O": "0", "I": "1"}.get(chars[i], chars[i])
    fixed = "".join(chars)
    fixed = f"{fixed[:3]} {fixed[3:]}"
    return fixed if _CA_POSTAL.match(fixed) else None


# ---------- اعتبارسنجی ----------


def _today_shamsi():
    t = timezone.localdate()
    return jalali.gregorian_to_jalali(t.year, t.month, t.day)


def validate(data):
    """خروجی: {فیلد: پیام خطا}. فقط فیلدهای قابل مشاهده و غیرخالی بررسی می‌شوند."""
    errors = {}
    visible = set(visible_fields(data))
    value = lambda k: data.get(k) or ""  # noqa: E731
    today = _today_shamsi()

    for key in SHAMSI_FIELDS:
        if key in visible and value(key):
            parts = parse_shamsi(value(key))
            if not parts:
                errors[key] = "تاریخ را به شکل سال/ماه/روز شمسی وارد کنید، مثل ۱۴۰۲/۰۶/۱۵."
            elif parts[0] > 1600:
                errors[key] = "این تاریخ میلادی به نظر می‌رسد؛ تاریخ فرم باید شمسی باشد."
            elif parts[0] < 1280 or not jalali.is_valid_jalali(*parts):
                errors[key] = "این تاریخ شمسی معتبر نیست."
            elif key != "form_date" and parts > today:
                errors[key] = "این تاریخ در آینده است."
    birth, exit_ = parse_shamsi(value("birth_date")), parse_shamsi(value("last_exit_date"))
    if birth and exit_ and "birth_date" not in errors and "last_exit_date" not in errors and exit_ < birth:
        errors["last_exit_date"] = "تاریخ خروج نمی‌تواند پیش از تاریخ تولد باشد."

    if "parent_declarant_name" in visible and len(value("parent_declarant_name")) > 120:
        errors["parent_declarant_name"] = "نام کامل والد نمی‌تواند بیش از ۱۲۰ حرف باشد."

    if value("national_id") and not is_valid_national_id(value("national_id")):
        errors["national_id"] = "کد ملی معتبر نیست (رقم کنترل نادرست است یا ۱۰ رقم نیست)."
    if value("birth_number") and not value("birth_number").isdigit():
        errors["birth_number"] = "شماره شناسنامه فقط رقم دارد."

    for key in LATIN_NAME_FIELDS:
        if value(key) and not _LATIN_NAME.match(value(key)):
            errors[key] = "فقط حروف انگلیسی (مطابق گذرنامه) وارد کنید."
        elif len(value(key)) > LATIN_MAX_LETTERS:
            errors[key] = f"بیش از {to_persian(LATIN_MAX_LETTERS)} حرف است و حتی با فشرده‌نویسی در خانه‌های فرم خوانا نمی‌ماند."

    if value("address") and _PO_BOX.search(value("address")):
        errors["address"] = "نشانی صندوق پستی پذیرفته نیست؛ نشانی محل سکونت را وارد کنید."
    postal = value("postal")
    if postal and not (_CA_POSTAL.match(postal) or _US_ZIP.match(postal)):
        fixed = corrected_postal(postal)
        errors["postal"] = (
            f"کد پستی معتبر نیست. آیا منظور «{fixed}» است؟ لطفاً بررسی کنید."
            if fixed else "کد پستی کانادا (A1A 1A1) یا آمریکا (12345) وارد کنید."
        )
    if value("email"):
        try:
            validate_email(value("email"))
        except ValidationError:
            errors["email"] = "ایمیل معتبر نیست."

    for spec in FIELDS:
        if spec.choices and value(spec.key) and value(spec.key) not in dict(spec.choices):
            errors[spec.key] = "گزینه انتخاب‌شده معتبر نیست."
    border = value("last_exit_border")
    if border and border != borders.OTHER and border not in borders.ALL:
        errors["last_exit_border"] = "مرز را از فهرست انتخاب کنید یا «سایر» را بزنید."
    return errors


def required_missing(data, confirmed_blank=()):
    """فیلدهای اجباری قابل مشاهده که خالی‌اند و خالی‌ماندنشان تأیید نشده."""
    visible = set(visible_fields(data))
    confirmed_blank = set(confirmed_blank) - {"birth_date", "parent_declarant_name"}
    return [
        f.key for f in FIELDS
        if f.key in visible and f.required and not (data.get(f.key) or "").strip() and f.key not in confirmed_blank
    ]


# ---------- پیشنهادها ----------

CUSTOMER_SOURCES = {
    "first_name": "first_name_fa",
    "last_name": "last_name_fa",
    "first_en": "first_name_en",
    "last_en": "last_name_en",
    "national_id": "national_id",
    "phone": "phone_mobile",
    "home_phone": "phone_home",
    "email": "email",
}


LATIN_NAME_TARGETS = ("first_en", "last_en")
READING_SOURCE = "خواندن گذرنامه"


def reading_values(case):
    """
    مقدارهای قابل‌پیشنهاد از آخرین خواندن معتبر MRZ (cto-answers-9 و ۱۳): فقط وقتی هر پنج رقم کنترل درست باشد.
    نام لاتین عیناً از ردیف اول؛ جنسیت از M/F؛ کد ملی فقط اگر شماره شخصی ۱۰ رقم و رقم کنترل کد ملی درست باشد.
    تاریخ تولد MRZ میلادی است و هرگز به‌عنوان تاریخ شمسی فرم پیشنهاد نمی‌شود (بند ۳۹).
    متن چاپی (data["viz"]، passport_viz): نام پدر، محل و تاریخ تولد شمسیِ چاپ‌شده، شماره شناسنامه و کد ملی؛
    فقط مقدارهایی که دو خواندن فارسی رویشان یکی بوده و کنترل‌ها را گذرانده‌اند.
    """
    from dastyar.documents.operations import latest_valid_reading

    reading = latest_valid_reading(case)
    if reading is None:
        return {}
    d = reading.data
    values = {}
    if d.get("given_names") and d.get("surname"):
        values["first_en"] = normalize("first_en", d["given_names"])
        values["last_en"] = normalize("last_en", d["surname"])
    if d.get("sex") in ("M", "F"):
        values["gender"] = Gender.MALE.value if d["sex"] == "M" else Gender.FEMALE.value
    personal = (d.get("personal_number") or "").strip()
    if len(personal) == 10 and personal.isdigit() and is_valid_national_id(personal):
        values["national_id"] = personal
    # متن چاپی گذرنامه (passport_viz): فقط مقدارهایی که دو خواندن روی آن‌ها یکی بوده‌اند. کد ملی MRZ مقدم است.
    for key, value in (d.get("viz") or {}).items():
        if key in VIZ_KEYS and value and key not in values:
            value = normalize(key, value)
            if value and (key != "national_id" or is_valid_national_id(value)):
                values[key] = value
    return values


VIZ_KEYS = ("father", "father_en", "birth_place", "birth_date", "birth_number", "national_id")


LICENCE_SOURCE = "خواندن گواهینامه انتاریو (فقط اگر نشانی هنوز معتبر و به‌روز است تأیید کنید)"
LICENCE_KEYS = ("address", "unit", "city", "province", "postal")


def licence_values(case):
    """نشانی خوانده‌شده از گواهینامه انتاریو (چک‌لیست ۲۵ و ۲۶)؛ فقط از خواندن معتبر و فقط پیشنهاد."""
    from dastyar.documents.operations import latest_valid_licence_reading

    reading = latest_valid_licence_reading(case)
    if reading is None:
        return {}
    d = reading.data
    values = {}
    for key in LICENCE_KEYS:
        if d.get(key):
            value = normalize(key, d[key])
            if value:
                values[key] = value
    return values


def reading_source_label(key):
    return LICENCE_SOURCE if key in LICENCE_KEYS else READING_SOURCE


def all_reading_values(case):
    return {**licence_values(case), **reading_values(case)}


def _apply_reading(case, data, out):
    for key, value in all_reading_values(case).items():
        label = reading_source_label(key)
        # نشانی گواهینامه همیشه تأیید جداگانه می‌خواهد: معتبر و به‌روز بودن آن را مسئول دفتر تأیید می‌کند (چک‌لیست ۷۰)
        review = key in LICENCE_KEYS
        existing, current = out.get(key), data.get(key) or ""
        if not current:
            if existing is None:
                out[key] = {"value": value, "source": label, "needs_review": review, "conflict": False,
                            "from_reading": True}
            elif existing["value"] != value:
                existing["reading_alt"] = {"value": value, "source": label}
        elif current != value:
            if existing is None:
                out[key] = {"value": value, "source": label, "needs_review": True, "conflict": True,
                            "from_reading": True}
            elif existing["value"] != value:
                existing["reading_alt"] = {"value": value, "source": label}

# تصویر گذرنامه کنار فیلدها فقط بلوک اطلاعات را نشان می‌دهد، نه کل صفحه (docs/cto-answers-10.md).
# تصویر کامل در پرونده می‌ماند و از خود مدرک باز می‌شود.
INFO_BLOCK_ITEMS = ("passport_bio_page",)
# ناحیه پیش‌فرض بلوک اطلاعات (نسبی، از گوشه بالا-چپ تصویر) برای چیدمان استاندارد ICAO: عکس در سمت چپ،
# فیلدهای متنی سمت راست، سطرهای MRZ پایین. این فقط حدس برای نما است، نه داده؛ دفتر می‌تواند برای هر
# تصویر ناحیه را تنظیم کند و تنظیمش ذخیره می‌شود. خواندن خودکار قدم ۵ می‌تواند آن را دقیق کند.
DEFAULT_INFO_REGION = {"x": 0.33, "y": 0.05, "w": 0.65, "h": 0.65}


def suggest(case, data):
    """
    پیشنهاد برای فیلدهای خالی و بدون ابهام (بند ۳۵). خروجی:
    {فیلد: {"value", "source", "needs_review", "conflict"}}

    قانون دور نهم: همه این‌ها فقط پیشنهادند و بدون تأیید ذخیره نمی‌شوند. نام لاتین فقط از منبع گذرنامه
    می‌آید (واردشده از گذرنامه هنگام تشکیل پرونده، یا خواندن خودکار قدم ۵)؛ هرگز از برگردان نام فارسی
    ساخته نمی‌شود، و «نام پدر انگلیسی» فقط از برچسب چاپی Father's Name روی خود گذرنامه می‌آید. اگر منبع نباشد، فیلد خالی می‌ماند.
    """
    from dastyar.customers.models import Customer

    out = {}
    customer = case.customer
    for key, attr in CUSTOMER_SOURCES.items():
        if key in LATIN_NAME_TARGETS and customer.latin_name_source not in Customer.LATIN_SOURCES:
            continue
        source_value = normalize(key, getattr(customer, attr, ""))
        if not source_value:
            continue
        source_label = "مشخصات مشتری"
        if key in LATIN_NAME_TARGETS:
            source_label = (
                "خواندن گذرنامه" if customer.latin_name_source == Customer.LATIN_FROM_PASSPORT_READING
                else "نام انگلیسی واردشده از گذرنامه هنگام تشکیل پرونده"
            )
        current = data.get(key) or ""
        if not current:
            out[key] = {"value": source_value, "source": source_label, "needs_review": False, "conflict": False}
        elif current != source_value:
            # مقدار تأییدشده بدون اجازه جایگزین نمی‌شود؛ فقط اختلاف نمایش داده می‌شود (بند ۳۲).
            out[key] = {"value": source_value, "source": source_label, "needs_review": True, "conflict": True}
    _apply_reading(case, data, out)
    # محل صدور روی گذرنامه چاپ نمی‌شود؛ محل تولد (ذخیره‌شده، یا پیشنهادِ همین خواندن) فقط پیشنهاد قابل‌ویرایش است
    birth_place = data.get("birth_place") or (
        out["birth_place"]["value"] if "birth_place" in out and not out["birth_place"]["conflict"] else "")
    if not data.get("issue_place") and birth_place:
        out["issue_place"] = {
            "value": birth_place, "source": "محل تولد (پیش‌فرض محل صدور؛ تأیید جداگانه لازم است)",
            "needs_review": True, "conflict": False,
        }
    if not data.get("form_date"):
        y, m, d = _today_shamsi()
        out["form_date"] = {"value": f"{y:04d}/{m:02d}/{d:02d}", "source": "امروز", "needs_review": False, "conflict": False}
    if not data.get("last_exit_border"):
        out["last_exit_border"] = {
            "value": borders.DEFAULT, "source": "مرز پیش‌فرض (بررسی و تأیید لازم است)",
            "needs_review": True, "conflict": False,
            # با «پذیرش همه پیشنهادها» اعمال نمی‌شود؛ فقط با تأیید صریح خود مسئول دفتر (جواب CTO دور ۱۵ مورد ۴۱)
            "explicit_only": True,
        }
    return out


DEFINITION = register(FormDefinition(
    code=FORM_CODE,
    title="فرم ۰۰۱ — پرسشنامه امور کنسولی (صفحه اول)",
    template_label="2022",
    sections=SECTIONS,
    fields=FIELDS,
    visible_fields=visible_fields,
    validate=validate,
    suggest=suggest,
))
