"""
تحلیل متن گواهینامه رانندگی انتاریو برای پیشنهاد نشانی (چک‌لیست ۲۵، ۲۶ و ۷۰).

قواعد:
- هیچ مقداری ساخته یا حدس زده نمی‌شود. فقط چیزی که روی مدرک چاپ شده و ساختارش با الگوی نشانی کانادایی
  می‌خواند (کد پستی انتاریو با حرف اول K, L, M, N, P؛ استان «ON») پیشنهاد می‌شود.
- شماره واحد فقط با برچسب «Unit / Apt / Suite / Ste» یا علامت «#» جدا می‌شود؛ هرگز از شماره خیابان حدس زده
  نمی‌شود (مثلاً «4-123 MAIN ST» همان‌طور که هست در نشانی می‌ماند).
- تاریخ تولد فقط وقتی کنار برچسب DOB باشد خوانده می‌شود و میلادی می‌ماند (فقط مرجع تطبیق؛ تبدیل خودکار ممنوع است).
- کد پستی بعد از اصلاح خطاهای رایج OCR فقط وقتی پذیرفته می‌شود که با الگوی دقیق بخواند.
"""

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field

_POSTAL_STRICT = re.compile(r"^[KLMNP][0-9][A-Z][0-9][A-Z][0-9]$")
_TAIL = re.compile(r"([A-Z0-9]{3})\s?([A-Z0-9]{3})\s*$")
_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"}
_TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"}
_UNIT_WORDS = r"(?:UNIT|APT|APARTMENT|SUITE|STE)\.?"
_UNIT_TRAIL = re.compile(r"^(?P<street>.*\S)[,\s]+(?:" + _UNIT_WORDS + r"\s*#?\s*|#\s*)(?P<unit>[A-Z0-9][A-Z0-9-]{0,7})$")
_UNIT_LEAD = re.compile(r"^(?:" + _UNIT_WORDS + r"\s*#?\s*|#\s*)(?P<unit>[A-Z0-9][A-Z0-9-]{0,7})[,\s]+(?P<street>\S.*)$")
_UNIT_ONLY = re.compile(r"^(?:" + _UNIT_WORDS + r"\s*#?\s*|#\s*)(?P<unit>[A-Z0-9][A-Z0-9-]{0,7})$")
_DOB_LINE = re.compile(r"\bD[O0]B\b|BIRTH|NAISSANCE")
_DATE = re.compile(r"\b((?:19|20)\d\d)[\s/.\-]((?:0[1-9])|(?:1[0-2]))[\s/.\-]((?:0[1-9])|(?:[12]\d)|(?:3[01]))\b")
_CITY_OK = re.compile(r"^[A-Z][A-Z .'\-]*[A-Z.]$")
_MAX_TEXT = 6000


@dataclass
class LicenceResult:
    valid: bool = False
    errors: list = field(default_factory=list)
    address: str = ""
    unit: str = ""
    city: str = ""
    province: str = ""
    postal: str = ""
    birth_date: object = None
    reads: int = 1

    def to_dict(self):
        d = dict(self.__dict__)
        d["birth_date"] = self.birth_date.isoformat() if self.birth_date else None
        return d


def _lines(text):
    out = []
    for raw in (text or "")[:_MAX_TEXT].upper().replace("\r", "\n").split("\n"):
        line = re.sub(r"[^A-Z0-9 #.,'\-/]", " ", raw)
        line = re.sub(r"\s+", " ", line).strip(" ,")
        if line:
            out.append(line)
    return out


def fix_postal(first3, last3):
    """حرف/رقم‌های اشتباه رایج OCR را در جایگاه‌های ثابت اصلاح می‌کند؛ فقط نتیجه با الگوی دقیق پذیرفته می‌شود."""
    token = first3 + last3
    chars = []
    for i, c in enumerate(token):
        if i % 2 == 0:  # جایگاه حرف
            chars.append(_TO_LETTER.get(c, c) if c.isdigit() else c)
        else:  # جایگاه رقم
            chars.append(_TO_DIGIT.get(c, c) if c.isalpha() else c)
    fixed = "".join(chars)
    if _POSTAL_STRICT.match(fixed):
        return fixed[:3] + " " + fixed[3:]
    return None


def _split_unit(line):
    m = _UNIT_TRAIL.match(line) or _UNIT_LEAD.match(line)
    if m:
        return m.group("street").strip(" ,"), m.group("unit")
    return line, ""


_POSTAL_ANY = re.compile(r"(?<![A-Z0-9])([A-Z0-9]{3})\s?([A-Z0-9]{3})(?![A-Z0-9])")
_PROVINCE_BEFORE = re.compile(r"[ ,][O0]N[ ,]*$")


def _find_postal(lines):
    """آخرین خطی که با کد پستی معتبر تمام می‌شود: (شماره خط، متن قبل از کد، کد)."""
    for i in range(len(lines) - 1, -1, -1):
        m = _TAIL.search(lines[i])
        if not m:
            continue
        postal = fix_postal(m.group(1), m.group(2))
        if postal:
            return i, lines[i][:m.start()].strip(" ,"), postal
    # روی کارت واقعی، خواندن یک‌تکه گاهی متن ستون کناری (مثل «DD/REF») را به ته همان خط می‌چسباند.
    # پس کد پستی وسط خط هم پذیرفته می‌شود، ولی فقط وقتی درست بعد از «ON» آمده باشد؛ متن بعدش دور ریخته می‌شود.
    for i in range(len(lines) - 1, -1, -1):
        for m in _POSTAL_ANY.finditer(lines[i]):
            before = lines[i][:m.start()]
            postal = fix_postal(m.group(1), m.group(2))
            if postal and _PROVINCE_BEFORE.search(" " + before):
                return i, before.strip(" ,"), postal
    return None


_LABEL_LINE = re.compile(r"/")  # برچسب‌های دوزبانه کارت (NAME/NOM، DD/REF، ...) هیچ‌وقت خط نشانی نیستند
_STREET_START = re.compile(r"^(?:\d|#|" + _UNIT_WORDS + r")")


def _street_index(lines, city_idx):
    """نزدیک‌ترین خط بالای شهر که شبیه نشانی است؛ خط برچسب یا متن ستون کناری رد می‌شود (حداکثر سه خط بالاتر)."""
    for i in range(city_idx - 1, max(-1, city_idx - 4), -1):
        line = lines[i]
        if _LABEL_LINE.search(line) or not _STREET_START.match(line):
            continue
        return i
    return city_idx - 1


def _birth_date(lines):
    for line in lines:
        if not _DOB_LINE.search(line):
            continue
        m = _DATE.search(line)
        if m:
            try:
                return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                return None
    return None


# ---------- پاک‌سازی خطاهای رایج OCR روی کارت واقعی (آزمون دفتر ۲۴ دسامبر ۲۰۲۶) ----------
# طرح امنیتی کارت گاهی یک حرف یا عدد اضافه به ته خط خیابان (مثلاً «LANE OH») یا سر خط شهر می‌چسباند، و رقم اول
# شماره خانه را از بقیه جدا می‌کند («5 63»). این‌ها فقط پاک‌سازی شکل متن‌اند؛ مقدار تازه‌ای ساخته نمی‌شود و نتیجه
# همچنان فقط پیشنهاد است و باید با خود کارت مقایسه و تأیید شود.
_STREET_TYPES = {
    "ST", "STREET", "AVE", "AV", "AVENUE", "RD", "ROAD", "DR", "DRIVE", "BLVD", "BOULEVARD", "CRT", "CT", "COURT",
    "CRES", "CRESCENT", "LN", "LANE", "WAY", "PL", "PLACE", "PKWY", "PARKWAY", "CIR", "CIRCLE", "TRAIL", "TR", "TRL",
    "HWY", "HIGHWAY", "SQ", "SQUARE", "TERR", "TERRACE", "GATE", "GT", "GROVE", "GRV", "HTS", "HEIGHTS", "LINE",
    "SIDEROAD", "CONC", "PARK", "PATH", "ROW", "WALK", "GDNS", "GARDENS", "MEWS", "HILL", "LANDING", "COMMON", "VIEW",
}
_DIRECTIONS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW", "NORTH", "SOUTH", "EAST", "WEST"}
_SAINT = {"ST", "STE", "ST."}


def clean_street(line):
    tokens = line.split()
    # بعد از آخرین نوع خیابان (LANE، ST، ...) فقط جهت (N، E، ...) می‌ماند؛ تکه‌های کوتاه بی‌معنی حذف می‌شوند
    last = max((i for i, t in enumerate(tokens) if t.strip(".") in _STREET_TYPES and i > 0), default=None)
    if last is not None:
        tail = tokens[last + 1:]
        if tail and all(len(t) <= 3 for t in tail):
            keep = tokens[:last + 1]
            if tail[0] in _DIRECTIONS:
                keep.append(tail[0])
            tokens = keep
    # «5 63 QUAIL ...»: رقم تکی جداافتاده از شماره خانه (روی کارت انتاریو شماره خانه هیچ‌وقت دو تکه نیست)
    if len(tokens) >= 3 and re.fullmatch(r"\d", tokens[0]) and re.fullmatch(r"\d{1,5}", tokens[1]) \
            and re.match(r"[A-Z]", tokens[2]):
        tokens = [tokens[0] + tokens[1]] + tokens[2:]
    return " ".join(tokens)


def clean_city(city):
    tokens = city.split()
    # تکه یک یا دو حرفی سر نام شهر (مثل «HE THORNHILL») حذف می‌شود، جز «ST/STE» (مثل ST CATHARINES)
    while len(tokens) > 1 and len(tokens[0]) <= 2 and tokens[0] not in _SAINT:
        tokens = tokens[1:]
    return " ".join(tokens)


_VOTE_KEYS = ("address", "unit", "city", "province", "postal")


def vote(results):
    """
    چند خواندن جداگانه از یک کارت (مرورگر + سرور): برای هر فیلد، مقداری که بیشتر خواندن‌ها روی آن توافق دارند.
    در تساوی، خواندن اول (مرورگر) می‌ماند. فقط خواندن‌های معتبر رأی دارند.
    """
    valid = [r for r in results if r.valid]
    if not valid:
        return results[0] if results else LicenceResult(errors=["متنی خوانده نشد."])
    # خواندنی که خط خیابان را نیافت ولی شهر و کد پستی را درست کنار هم خواند، برای همان شهر و کد پستی رأی دارد
    partial = [r for r in results if not r.valid and r.city and r.postal]
    out = LicenceResult(valid=True)
    for key in _VOTE_KEYS:
        voters = valid if key in ("address", "unit") else valid + partial
        counts = Counter(getattr(r, key) for r in voters if getattr(r, key))
        if counts:
            setattr(out, key, counts.most_common(1)[0][0])
    # نشانی بدون شهر یا کد پستی معنی ندارد
    if not (out.address and out.city and out.postal):
        return valid[0]
    births = Counter(r.birth_date for r in valid if r.birth_date)
    out.birth_date = births.most_common(1)[0][0] if births else None
    out.reads = len(valid)
    return out


def parse_licence_text(text):
    result = LicenceResult()
    lines = _lines(text)
    result.birth_date = _birth_date(lines)
    found = _find_postal(lines)
    if not found:
        result.errors.append("کد پستی انتاریو روی مدرک پیدا نشد.")
        return result
    idx, before, result.postal = found
    # شهر و استان: همان خط قبل از کد پستی، یا خط بالاتر اگر کد پستی تنها در خط خودش باشد
    city_idx = idx
    if not before:
        city_idx = idx - 1
        before = lines[city_idx] if city_idx >= 0 else ""
    m = re.match(r"^(?P<city>.*?)[ ,]+(?P<prov>[A-Z0]{2})$", before)
    if not m:
        result.errors.append("شهر و استان کنار کد پستی پیدا نشد.")
        return result
    prov = m.group("prov").replace("0", "O")
    if prov != "ON":
        result.errors.append("استان روی مدرک «ON» (انتاریو) نیست.")
        return result
    city = clean_city(m.group("city").strip(" ,"))
    if not _CITY_OK.match(city):
        result.errors.append("نام شهر خوانا نیست.")
        return result
    result.province, result.city = "ON", city
    # نشانی: خط بالای شهر؛ اگر آن خط فقط واحد باشد، خیابان خط بالاترِ آن است.
    # اگر خط خیابان پیدا نشود، شهر و کد پستی فقط برای رأی‌گیری (vote) می‌مانند و خواندن معتبر نیست.
    street_idx = _street_index(lines, city_idx)
    if street_idx < 0:
        result.errors.append("خط نشانی خیابان پیدا نشد.")
        return result
    street_line, unit = _split_unit(lines[street_idx])
    only = _UNIT_ONLY.match(lines[street_idx])
    if only and street_idx - 1 >= 0:
        unit = only.group("unit")
        street_line = lines[street_idx - 1]
        street_line, unit2 = _split_unit(street_line)
        unit = unit or unit2
    if not (re.search(r"\d", street_line) and re.search(r"[A-Z]{2}", street_line)):
        result.errors.append("خط نشانی خیابان پیدا نشد.")
        return result
    result.address, result.unit = clean_street(street_line), unit
    result.valid = True
    return result
