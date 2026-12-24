"""
خواندن متن چاپی صفحه مشخصات گذرنامه (بخش قابل‌خواندن بالای MRZ) — فقط پیشنهاد.

جواب CTO دور ۱۳، سؤال ۳: متن لاتین خوانده می‌شود؛ OCR فارسی فقط «پیشنهاد کمکی» می‌دهد و هرگز بدون تأیید
ذخیره نمی‌شود. مرورگر متن خام را می‌فرستد؛ این ماژول تحلیل می‌کند و فقط مقدارهای پذیرفته‌شده ذخیره می‌شوند.

قواعد (حدس ممنوع):
- هر مقدار فقط از کنار برچسب چاپی خودش برداشته می‌شود و باید در آن خواندن یکتا باشد.
- مقدار فارسی (نام پدر، محل تولد، شماره شناسنامه، کد ملی) فقط وقتی پیشنهاد می‌شود که دست‌کم دو خواندن جداگانه
  فارسی دقیقاً یک مقدار بدهند و آن مقدار از هر مقدار دیگر رأی بیشتری داشته باشد (رأی اکثریت). در تساوی فیلد خالی می‌ماند.
- کد ملی علاوه بر آن باید رقم کنترل درست داشته باشد.
- تاریخ تولد همان تاریخ شمسی چاپ‌شده است، نه تبدیل خودکار تاریخ MRZ (بند ۳۹ و ۲۵۳ چک‌لیست). فقط وقتی پیشنهاد
  می‌شود که دست‌کم یک خواندن فارسی دقیقاً با تاریخ تولد MRZ (رقم کنترل درست) بخواند؛ در غیر این صورت خالی می‌ماند.
- نام پدر لاتین فقط از برچسب «Father's Name» و فقط با حروف A تا Z.
"""

import re
from collections import Counter

from dastyar.core import jalali
from dastyar.core.digits import to_latin
from dastyar.customers.validators import is_valid_national_id

_MAX_TEXT = 6000
MAX_READS = 6

# OCR فارسی روی گذرنامه واقعی برچسب‌ها را گاهی با یک حرف اشتباه می‌خواند («بدر»، «پدز»)؛ شکل‌های نزدیک هم پذیرفته می‌شوند
_FA_FATHER = r"نام[\s‌]*[پبت][دذ][رز]"
_FA_BIRTH_PLACE = r"محل[\s‌]*تولد"
_FA_BIRTH_DATE = r"تاریخ[\s‌]*تولد"
# گذرنامه‌های جدید هر دو را در یک سطر دارند: «تاریخ و محل تولد: ۱۳۶۹/۰۲/۳۰ - تهران»
_FA_BIRTH_BOTH = r"تاریخ[\s‌]*و[\s‌]*محل[\s‌]*تولد"
# همان سطر ترکیبی وقتی بخشی از برچسب ناخوانا خوانده شده: «… و محل تولد:» یا «و … و … تولد:»
_FA_BIRTH_BOTH_LOOSE = r"(?:\S+[\s‌]+){0,2}و[\s‌]+(?:\S+[\s‌]+){0,3}?تولد"
_FA_BIRTH_NUMBER = r"(?:شماره[\s‌]*(?:ی|ٔ)?[\s‌]*)?شناس[\s‌]*نامه"
_FA_NATIONAL_ID = r"(?:کد|شماره|\S{2,6})[\s‌]*(?:ی|ٔ)?[\s‌]*ملی"
_EN_FATHER = r"FATHER['’`]?S?\s*NAME"

_PERSIAN_WORD = re.compile(r"^[؀-ۿ‌ ]{2,40}$")
_LABEL_WORDS = re.compile(r"^(?:نام|پدر|تولد|محل|تاریخ|شماره|ملی|کد)(?:\s|$)")


def _clean(text):
    text = (text or "")[:_MAX_TEXT]
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ـ", "")
    text = re.sub(r"[‎‏‪-‮⁦-⁩]", "", text)
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]


def _labelled(lines, label, parse):
    """
    مقدار کنار برچسب. فقط «اولین تکه» بعد از برچسب برداشته می‌شود (یا آخرین تکه قبل از آن، چون OCR ترتیب
    راست‌به‌چپ را گاهی برعکس می‌دهد)؛ بقیه سطر، که معمولاً متن ستون دیگر صفحه است، کنار گذاشته می‌شود.
    مقدار فقط اگر در آن خواندن یکتا باشد پذیرفته می‌شود.
    """
    after = re.compile(rf"(?:^|\s)(?:{label})\s*[:：\-]?\s*(.+)$", re.I)
    before = re.compile(rf"^(.+?)\s*[:：\-]?\s*(?:{label})\s*[:：]?$", re.I)
    found = set()
    for line in lines:
        for pattern, at_start in ((after, True), (before, False)):
            m = pattern.search(line)
            if m:
                value = parse(m.group(1).strip(" :：-"), at_start)
                if value:
                    found.add(value)
    return found.pop() if len(found) == 1 else None


def _token(regex, text, at_start):
    m = re.search(rf"^(?:{regex})(?=\s|$)" if at_start else rf"(?:^|(?<=\s))(?:{regex})$", text)
    return m.group(0) if m else None


# حروف فارسی بدون رقم (رقم‌های فارسی هم در همان بلوک یونیکد هستند)
_FA_LETTERS = "[\u0621-\u063A\u0641-\u064A\u067E\u0686\u0698\u06A9\u06AF\u06CC\u200c]+"


def _persian_name(value, at_start=True):
    value = _token(rf"{_FA_LETTERS}(?: {_FA_LETTERS}){{0,2}}", re.sub(r"\s+", " ", value).strip(), at_start)
    if not value or len(value) < 2 or _LABEL_WORDS.match(value):
        return None
    return value


def _digits(value, lo, hi, at_start=True):
    token = _token(r"\d+", to_latin(value).strip(), at_start)
    return token if token and lo <= len(token) <= hi else None


def _national_id(value, at_start=True):
    # OCR فارسی گروه‌های «۰۰۱-۲۳۴۵۶۷-۹» را گاهی برعکس می‌دهد؛ فقط وقتی هر دو جداکننده و الگوی ۱-۶-۳ مانده باشد برگردانده می‌شود
    latin = to_latin(value).strip()
    sep = r"\s*[-–—]\s*"
    grouped = _token(rf"\d{{3}}{sep}\d{{6}}{sep}\d", latin, at_start)
    rev = _token(rf"\d{sep}\d{{6}}{sep}\d{{3}}", latin, at_start)
    plain = _token(r"\d{10}", latin, at_start)
    number = None
    if grouped:
        number = re.sub(r"\D", "", grouped)
    elif rev:
        g = re.findall(r"\d+", rev)
        number = g[2] + g[1] + g[0]
    elif plain:
        number = plain
    return number if number and is_valid_national_id(number) else None


def _shamsi(value, at_start=True):
    token = _token(r"\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2}", to_latin(value).strip(), at_start)
    if not token:
        return None
    y, mo, d = (int(x) for x in re.findall(r"\d+", token))
    if not (1280 <= y <= 1500 and jalali.is_valid_jalali(y, mo, d)):
        return None
    return f"{y:04d}/{mo:02d}/{d:02d}"


def _latin_name(value, at_start=True):
    # فقط کلمه‌های تمام‌حرف‌بزرگ A تا Z؛ اولین کلمه‌ای که این‌طور نباشد (متن ستون فارسی) پایان نام است
    token = _token(r"[A-Z][A-Z'\-]+(?: [A-Z][A-Z'\-]+){0,3}", re.sub(r"\s+", " ", value).strip(), at_start)
    if not token or re.search(r"\b(?:NAME|SURNAME|DATE|SEX|PLACE)\b", token):
        return None
    return token


def _birth_both(lines):
    """
    سطر ترکیبی «تاریخ و محل تولد». مقدار بعد از برچسب دو تکه دارد که با خط تیره جدا شده‌اند؛ OCR ترتیب را گاهی
    برعکس می‌دهد، پس هر تکه جدا سنجیده می‌شود: یکی تاریخ شمسی معتبر و دیگری نام شهر. فقط مقدار یکتا پذیرفته می‌شود.
    """
    pattern = re.compile(rf"(?:^|\s)(?:{_FA_BIRTH_BOTH})\s*[:：]?\s*(.+)$")
    loose = re.compile(rf"(?:^|\s)(?:{_FA_BIRTH_BOTH_LOOSE})\s*[:：]\s*(.+)$")
    dates, places = set(), set()
    for line in lines:
        m = pattern.search(line) or loose.search(line)
        if not m:
            continue
        # جداکننده روی گذرنامه خط تیره است؛ OCR آن را گاهی «+» یا «#» می‌خواند
        parts = [p.strip(" :：") for p in re.split(r"\s*[-–—+#]\s*", m.group(1)) if p.strip(" :：")]
        for part in parts[:2]:
            date = _shamsi(part, True) or _shamsi(part, False)
            if date:
                dates.add(date)
                continue
            place = _persian_name(part, True)
            if place:
                places.add(place)
    return (dates.pop() if len(dates) == 1 else None, places.pop() if len(places) == 1 else None)


def _persian_values(text):
    lines = _clean(text)
    # «تاریخ و محل تولد» برچسب «محل تولد» را هم در خود دارد؛ سطرهای ترکیبی جدا تحلیل می‌شوند
    both = re.compile(rf"{_FA_BIRTH_BOTH}|(?:{_FA_BIRTH_BOTH_LOOSE})\s*[:：]")
    single = [line for line in lines if not both.search(line)]
    both_date, both_place = _birth_both(lines)
    return {
        "father": _labelled(single, _FA_FATHER, _persian_name),
        "birth_place": both_place or _labelled(single, _FA_BIRTH_PLACE, _persian_name),
        "birth_date": both_date or _labelled(single, _FA_BIRTH_DATE, _shamsi),
        "birth_number": _labelled(single, _FA_BIRTH_NUMBER, lambda v, a: _digits(v, 1, 10, a)),
        "national_id": _labelled(single, _FA_NATIONAL_ID, _national_id) or _any_national_id(lines),
        "_dates": _all_shamsi(lines),
    }


def _any_national_id(lines):
    """
    کد ملی بدون برچسب خوانا: تنها عدد ده‌رقمی (یا ۳-۶-۱) با رقم کنترل درست در این خواندن. رقم کنترل کد ملی
    هر خطای تک‌رقمی را می‌گیرد و شماره گذرنامه حرف دارد؛ باز هم توافق دو خواندن لازم است.
    """
    found = set()
    for line in lines:
        latin = to_latin(line)
        for m in re.finditer(r"(?<!\d)(\d{3}\s*[-–—]\s*\d{6}\s*[-–—]\s*\d|\d{10})(?!\d)", latin):
            number = re.sub(r"\D", "", m.group(1))
            if is_valid_national_id(number):
                found.add(number)
    return found.pop() if len(found) == 1 else None


def _all_shamsi(lines):
    """همه تاریخ‌های شمسی معتبر این خواندن (برای مقایسه با تاریخ تولد MRZ، بدون نیاز به برچسب)."""
    out = set()
    for line in lines:
        for m in re.finditer(r"\d{4}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{1,2}", to_latin(line)):
            date = _shamsi(m.group(0))
            if date:
                out.add(date)
    return out


def parse_viz(latin_text, persian_texts, mrz_birth_date=None):
    """
    خروجی: dict فقط با مقدارهای پذیرفته‌شده (کلیدهای فرم ۰۰۱: father، father_en، birth_place، birth_date،
    birth_number، national_id). mrz_birth_date: تاریخ میلادی MRZ با رقم کنترل درست، فقط برای کنترل.
    """
    values = {}
    father_en = _labelled(_clean(latin_text), _EN_FATHER, _latin_name)
    if father_en:
        values["father_en"] = father_en

    reads = [_persian_values(t) for t in (persian_texts or [])[:MAX_READS]]
    # رأی اکثریت: مقداری که دست‌کم دو خواندن جداگانه دقیقاً همان را بدهند و از هر مقدار دیگر رأی بیشتری داشته باشد.
    # (گذرنامه واقعی ۲۴ دسامبر: یک خواندن از چند خواندن محل تولد را یک حرف متفاوت داد و قاعده قبلی فیلد را خالی گذاشت.)
    # تساوی یعنی فیلد خالی می‌ماند. نتیجه همچنان فقط پیشنهاد است و بدون تأیید ذخیره نمی‌شود.
    for key in ("father", "birth_place", "birth_number", "national_id"):
        counts = Counter(r[key] for r in reads if r[key]).most_common(2)
        if counts and counts[0][1] >= 2 and (len(counts) == 1 or counts[0][1] > counts[1][1]):
            values[key] = counts[0][0]

    # تاریخ تولد: همان تاریخ شمسیِ چاپ‌شده، فقط اگر دقیقاً با تاریخ تولد گذرنامه (رقم کنترل درست) بخواند.
    # چون دو منبع مستقل (چاپ و ردیف ماشینی) هم را تأیید می‌کنند، یک خواندن فارسی کافی است؛ بدون تاریخ کنترل، پیشنهادی نیست.
    if mrz_birth_date is not None:
        y, m, d = jalali.gregorian_to_jalali(mrz_birth_date.year, mrz_birth_date.month, mrz_birth_date.day)
        expected = f"{y:04d}/{m:02d}/{d:02d}"
        # بدون برچسب هم کافی است: هر جای خواندن همان تاریخ آمده باشد (دو منبع مستقل هم را تأیید می‌کنند)
        if any(r["birth_date"] == expected or expected in r["_dates"] for r in reads):
            values["birth_date"] = expected
    return values
