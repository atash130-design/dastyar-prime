"""
تحلیل خط ماشین‌خوان گذرنامه (MRZ، ICAO 9303، قالب TD3: دو ردیف ۴۴ نویسه‌ای).

خروجی OCR همیشه خطا دارد. قواعد این ماژول (docs/cto-answers-9.md و ۱۳):
- هیچ مقداری ساخته نمی‌شود. تصحیح خطاهای رایج OCR (مثل O به‌جای ۰) فقط وقتی پذیرفته می‌شود که
  رقم کنترل همان فیلد بعد از تصحیح درست باشد.
- خواندن فقط وقتی «معتبر» است که رقم‌های کنترل شماره گذرنامه، تاریخ تولد و تاریخ انقضا و رقم کنترل
  ترکیبی همه درست باشند. نام‌ها رقم کنترل ندارند؛ پس از خواندن معتبر هم فقط پیشنهادند و تأیید می‌خواهند.
- نام لاتین عیناً همان خط ۱ است؛ هرگز از نام فارسی ساخته نمی‌شود.
"""

import datetime
import re
from dataclasses import dataclass, field

LINE_LENGTH = 44
_WEIGHTS = (7, 3, 1)
_ALLOWED = re.compile(r"[^A-Z0-9<]")

# اشتباه‌های رایج OCR: در جایگاه عددی حرف به رقم، و در جایگاه حرفی رقم به حرف
_TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"}
_TO_ALPHA = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"}

# جایگاه‌های خط ۲ (TD3)
NUMBER, NUMBER_CHECK = slice(0, 9), 9
NATIONALITY = slice(10, 13)
DOB, DOB_CHECK = slice(13, 19), 19
SEX = 20
EXPIRY, EXPIRY_CHECK = slice(21, 27), 27
PERSONAL, PERSONAL_CHECK = slice(28, 42), 42
COMPOSITE_CHECK = 43
DIGIT_POSITIONS = (9, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 43)
ALPHA_POSITIONS = (10, 11, 12)


def char_value(c):
    if c == "<":
        return 0
    if c.isdigit():
        return int(c)
    return ord(c) - ord("A") + 10


def check_digit(text):
    """رقم کنترل ICAO: وزن‌های ۷، ۳، ۱ تکرارشونده؛ مجموع به پیمانه ۱۰."""
    return str(sum(char_value(c) * _WEIGHTS[i % 3] for i, c in enumerate(text)) % 10)


def clean_line(raw):
    """فقط A تا Z، ارقام و «<»؛ نویسه‌های شبیه «<» که OCR می‌سازد به «<» تبدیل می‌شوند."""
    text = (raw or "").upper().replace("«", "<").replace("‹", "<").replace("＜", "<")
    text = re.sub(r"\s+", "", text)
    return _ALLOWED.sub("", text)


def _parse_date(yymmdd, kind, today=None):
    if len(yymmdd) != 6 or not yymmdd.isdigit():
        return None
    today = today or datetime.date.today()
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    if kind == "dob":
        year = (1900 if yy > today.year % 100 else 2000) + yy
    else:  # انقضا: همیشه در آینده نزدیک؛ سده ۲۰۰۰
        year = 2000 + yy
    try:
        return datetime.date(year, mm, dd)
    except ValueError:
        return None


def _digits_fixed(line):
    """در جایگاه‌های عددی خطای رایج حرف→رقم را اصلاح می‌کند؛ بقیه را دست نمی‌زند."""
    chars = list(line)
    for i in DIGIT_POSITIONS:
        chars[i] = _TO_DIGIT.get(chars[i], chars[i])
    # تاریخ‌ها همیشه فقط رقم‌اند؛ شماره شخصی ترکیبی است و تصحیح نمی‌شود
    return "".join(chars)


def _alpha_fixed(line):
    chars = list(line)
    for i in ALPHA_POSITIONS:
        chars[i] = _TO_ALPHA.get(chars[i], chars[i])
    if chars[SEX] in _TO_ALPHA and chars[SEX] not in "<":
        chars[SEX] = {"1": "I"}.get(chars[SEX], chars[SEX])
    return "".join(chars)


def _score(line2):
    """چند رقم کنترل درست است (۰ تا ۵)."""
    if len(line2) != LINE_LENGTH:
        return -1
    ok = 0
    ok += line2[NUMBER_CHECK] == check_digit(line2[NUMBER])
    ok += line2[DOB_CHECK] == check_digit(line2[DOB])
    ok += line2[EXPIRY_CHECK] == check_digit(line2[EXPIRY])
    pc = line2[PERSONAL_CHECK]
    ok += pc == check_digit(line2[PERSONAL]) or (pc == "<" and set(line2[PERSONAL]) <= {"<"})
    ok += line2[COMPOSITE_CHECK] == check_digit(line2[0:10] + line2[13:20] + line2[21:43])
    return ok


def _candidates(line2):
    """نسخه‌های ممکن خط ۲ بعد از اصلاح طول و خطاهای رایج؛ بهترین بر اساس رقم‌های کنترل برگردانده می‌شود."""
    base = {line2}
    if len(line2) == LINE_LENGTH + 1:  # یک نویسه اضافه
        base |= {line2[:i] + line2[i + 1:] for i in range(len(line2))}
    elif len(line2) == LINE_LENGTH - 1:  # یک نویسه افتاده (بیشتر «<» یا رقم)
        for i in range(LINE_LENGTH):  # نویسه افتاده تقریباً همیشه پرکننده «<» است
            base.add(line2[:i] + "<" + line2[i:])
    elif len(line2) < LINE_LENGTH - 1:
        base.add(line2.ljust(LINE_LENGTH, "<"))
    fixed = set()
    for cand0 in base:
        if len(cand0) != LINE_LENGTH:
            continue
        for cand in _id_variants(cand0):
            fixed.add(cand)
            fixed.add(_alpha_fixed(_digits_fixed(cand)))
            fixed.add(_digits_fixed(cand))
    return fixed


# شماره گذرنامه و شماره شخصی ترکیبی از حرف و رقم‌اند؛ «O» و «I» ممکن است واقعی باشند.
# پس هر زیرمجموعه از آن‌ها امتحان می‌شود و فقط تفسیری که رقم کنترل را درست کند برنده می‌شود (docs/cto-answers-14.md، D1)
_ID_CONFUSABLE = {"O": "0", "I": "1"}
_MAX_ID_POSITIONS = 10


def _id_variants(line2):
    spots = [i for i in range(LINE_LENGTH)
             if (i < 9 or 28 <= i < 42) and line2[i] in _ID_CONFUSABLE]
    if len(spots) > _MAX_ID_POSITIONS:
        spots = spots[:_MAX_ID_POSITIONS]
    out = set()
    for mask in range(1 << len(spots)):
        chars = list(line2)
        for bit, i in enumerate(spots):
            if mask >> bit & 1:
                chars[i] = _ID_CONFUSABLE[chars[i]]
        out.add("".join(chars))
    return out


def _plausible(line2, today=None):
    """ساختار معقول خط ۲: کشور حرف، جنسیت M/F/«<»، تاریخ‌ها رقم و تقویمی، رقم‌های کنترل رقم."""
    if len(line2) != LINE_LENGTH:
        return False
    if not all(c.isalpha() or c == "<" for c in line2[NATIONALITY]) or line2[SEX] not in "MF<":
        return False
    if not all(line2[i].isdigit() for i in (NUMBER_CHECK, DOB_CHECK, EXPIRY_CHECK, COMPOSITE_CHECK)):
        return False
    # در شماره شخصی «<» فقط پرکننده انتهایی است؛ «<» وسط محتوا یعنی تعمیر نادرست (حرف واقعی بازسازی نمی‌شود)
    if "<" in line2[PERSONAL].rstrip("<"):
        return False
    return _parse_date(line2[DOB], "dob", today) is not None and _parse_date(line2[EXPIRY], "expiry", today) is not None


def best_line2(raw, today=None):
    """
    بهترین تفسیر خط ۲ و امتیازش (تعداد رقم‌های کنترل درست)؛ بدون تفسیر ۴۴ نویسه‌ای (None، -1).
    فقط تفسیرهای ساختاری معقول امتیاز می‌گیرند؛ وگرنه تعمیر طول با امتحان چند صد حالت ممکن بود
    اتفاقی چند رقم کنترل را درست کند و یک خط آشغال را بپذیرد.
    """
    line = clean_line(raw)
    scored = []
    for cand in sorted(_candidates(line)):  # sorted: نتیجه قطعی و تکرارپذیر
        if _plausible(cand, today):
            scored.append((_score(cand), cand))
    if scored:
        top = max(s for s, _ in scored)
        tops = sorted({c for s, c in scored if s == top})
        if len(tops) > 1:
            # دو خط متفاوت هر دو به یک اندازه درست‌اند: نمی‌توان فهمید کدام واقعی است. انتخاب اتفاقی ممنوع.
            if line in tops:
                return line, top  # خط اصلی بدون هیچ تعمیری خودش یکی از آن‌هاست
            return None, AMBIGUOUS
        return tops[0], top
    if len(line) == LINE_LENGTH:  # برای گزارش خطا: همان خط، بدون تصحیح
        return line, _score(line)
    return None, -1


AMBIGUOUS = -2


def _fix_line1(raw):
    """خط ۱: طول ۴۴ و پرکننده‌های انتهایی. نام‌ها رقم کنترل ندارند، پس تصحیح فقط ساختاری است."""
    line = clean_line(raw)
    # OCR گاهی «<» های پایان خط را K، C، L یا S می‌خواند؛ رشته‌های انتهایی ≥ ۳ نویسه یکسان از این‌ها پرکننده‌اند
    line = re.sub(r"([KCLSE])\1{2,}$", lambda m: "<" * len(m.group(0)), line)
    return line[:LINE_LENGTH].ljust(LINE_LENGTH, "<")


@dataclass
class MrzResult:
    line1: str = ""
    line2: str = ""
    valid: bool = False
    errors: list = field(default_factory=list)
    checks: dict = field(default_factory=dict)
    document_code: str = ""
    issuer: str = ""
    surname: str = ""
    given_names: str = ""
    names_reliable: bool = False
    passport_number: str = ""
    nationality: str = ""
    birth_date: object = None
    sex: str = ""
    expiry_date: object = None
    personal_number: str = ""

    def to_dict(self):
        d = {k: v for k, v in self.__dict__.items()}
        d["birth_date"] = self.birth_date.isoformat() if self.birth_date else None
        d["expiry_date"] = self.expiry_date.isoformat() if self.expiry_date else None
        return d


def parse_names(line1):
    """نام خانوادگی و نام از خط ۱: بعد از «P<ISS»، جدا شده با «<<»؛ «<» تکی فاصله است."""
    body = line1[5:].rstrip("<")
    if "<<" not in body:
        return "", "", False
    surname, _, given = body.partition("<<")
    # بعد از نام کوچک فقط پرکننده «<» می‌آید؛ هر چیزی بعد از «<<» بعدی خطای خواندن پرکننده‌هاست (مثل «<L<»)
    # و جزو نام نیست. اگر آن تکه بیش از یک حرف باشد، شاید نام واقعی باشد؛ پس نام‌ها قابل‌اعتماد نمی‌مانند.
    given = given.strip("<")
    given, _, trailing = given.partition("<<")
    trailing = trailing.replace("<", "")
    surname = surname.replace("<", " ").strip()
    given = given.replace("<", " ").strip()
    # رقم داخل نام نشانه خطای OCR است؛ حرف‌ها اصلاح می‌شوند ولی نتیجه «قابل‌اعتماد» نمی‌ماند اگر چیزی باقی بماند
    fix = lambda s: "".join(_TO_ALPHA.get(c, c) for c in s)  # noqa: E731
    surname, given = fix(surname), fix(given)
    reliable = (bool(surname) and bool(given) and re.fullmatch(r"[A-Z ]+", surname + given) is not None
                and len(trailing) <= 1)
    return surname, given, reliable


def parse_td3(raw_line1, raw_line2, today=None):
    """
    تحلیل دو ردیف MRZ. هرگز استثنا نمی‌دهد؛ خطاها در result.errors می‌آیند.
    result.valid فقط وقتی True است که همه رقم‌های کنترل مهم درست باشند.
    """
    result = MrzResult()
    line1 = _fix_line1(raw_line1)
    line2, score = best_line2(raw_line2, today)
    if line2 is None:
        result.line1 = line1
        result.errors.append(
            "ردیف دوم MRZ بیش از یک تفسیر معتبر دارد و نمی‌توان فهمید کدام درست است."
            if score == AMBIGUOUS else "ردیف دوم MRZ ۴۴ نویسه نیست و با اصلاح هم درست نشد."
        )
        return result
    result.line1, result.line2 = line1, line2

    if line1[0] != "P":
        result.errors.append("ردیف اول با P (گذرنامه) شروع نمی‌شود.")
    result.document_code = line1[:2].replace("<", "")
    result.issuer = line1[2:5].replace("<", "")
    result.surname, result.given_names, result.names_reliable = parse_names(line1)
    if not result.names_reliable:
        result.errors.append("نام‌های ردیف اول به‌طور قابل‌اعتماد خوانده نشد.")

    c = {
        "passport_number": line2[NUMBER_CHECK] == check_digit(line2[NUMBER]),
        "birth_date": line2[DOB_CHECK] == check_digit(line2[DOB]),
        "expiry_date": line2[EXPIRY_CHECK] == check_digit(line2[EXPIRY]),
        "personal_number": (line2[PERSONAL_CHECK] == check_digit(line2[PERSONAL]))
        or (line2[PERSONAL_CHECK] == "<" and set(line2[PERSONAL]) <= {"<"}),
        "composite": line2[COMPOSITE_CHECK] == check_digit(line2[0:10] + line2[13:20] + line2[21:43]),
    }
    result.checks = c
    labels = {"passport_number": "شماره گذرنامه", "birth_date": "تاریخ تولد", "expiry_date": "تاریخ انقضا",
              "personal_number": "شماره شخصی", "composite": "رقم کنترل ترکیبی"}
    for key, ok in c.items():
        if not ok:
            result.errors.append(f"رقم کنترل «{labels[key]}» درست نیست.")

    result.passport_number = line2[NUMBER].replace("<", "")
    result.nationality = line2[NATIONALITY].replace("<", "")
    result.birth_date = _parse_date(line2[DOB], "dob", today)
    result.expiry_date = _parse_date(line2[EXPIRY], "expiry", today)
    result.sex = line2[SEX] if line2[SEX] in "MF" else ""
    result.personal_number = line2[PERSONAL].replace("<", "")
    if c["birth_date"] and result.birth_date is None:
        result.errors.append("تاریخ تولد MRZ تاریخ معتبر تقویمی نیست.")
    if c["expiry_date"] and result.expiry_date is None:
        result.errors.append("تاریخ انقضای MRZ تاریخ معتبر تقویمی نیست.")

    # خواندن معتبر: هر پنج رقم کنترل + نام‌های قابل‌اعتماد + تاریخ‌های تقویمی معتبر
    # همه پنج رقم کنترل لازم است، از جمله شماره شخصی: بدون آن، تعمیر طول می‌توانست خطی با شماره شخصی
    # تغییرکرده را فقط با شانس ۱ از ۱۰ (رقم ترکیبی) بپذیرد.
    result.valid = (
        c["passport_number"] and c["birth_date"] and c["expiry_date"] and c["personal_number"] and c["composite"]
        and result.birth_date is not None and result.expiry_date is not None
        and result.names_reliable and line1[0] == "P"
    )
    return result


def find_mrz_lines(text):
    """از متن خام OCR (یا متن PDF) بهترین جفت ردیف پشت‌سرهم شبیه MRZ را پیدا می‌کند. خروجی: [(line1, line2)]."""
    lines = [clean_line(l) for l in re.split(r"[\r\n]+", text or "")]
    lines = [l for l in lines if len(l) >= 30]
    pairs = []
    for a, b in zip(lines, lines[1:]):
        if a.startswith("P") and ("<" in a or len(a) >= 40):
            pairs.append((a, b))
    return pairs
