"""
تولید PDF فرم ۰۰۱ (صفحه اول، قالب ۲۰۲۲) روی قالب رسمی خالی — چک‌لیست بندهای ۴۱ تا ۴۶ و ۷۴ و ۱۰۲ تا ۱۰۴.

- کاغذ Letter (۶۱۲×۷۹۲ pt) و مقیاس ۱۰۰٪؛ هیچ تغییر اندازه‌ای انجام نمی‌شود.
- قالب باید دقیقاً همان فایل تأییدشده باشد (اثر انگشت)؛ وگرنه فرم ساخته نمی‌شود.
- نام انگلیسی حرف‌به‌حرف در ۲۰ خانه، با حروف بزرگ؛ کد ملی رقم‌به‌رقم.
- تیک فقط از پاسخ صریح؛ هیچ تیکی حدس زده نمی‌شود. «فوق دیپلم» تیک رسمی ندارد.
- محل امضا خالی می‌ماند؛ نام اظهارکننده در خط «اینجانب» بالای آن درج می‌شود.
- مختصات همه در جدول‌های بالای فایل است. بر اساس اندازه‌گیری روی قالب رسمی تعیین شده و باید
  با نمونه چاپ‌شده واقعی دفتر مقایسه شود (چک‌لیست ۱۲۱.۸).
"""

import io
from pathlib import Path

from django.core.exceptions import ValidationError

from dastyar.officialforms import pdf as pdfkit

from . import borders
from .form001 import LATIN_MAX_LETTERS, display_value
from .models import Education, Gender, Military, ResidenceType, YesNo

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates_pdf" / "form001-2022.pdf"
# اثر انگشت قالب رسمی تأییدشده (نسخه October 21, 2022 از اپ قدیمی). اعتبار نهایی با دفتر است (بند ۱۱۷).
TEMPLATE_SHA256 = "d215397a8cc2dcd0d2dd79cb84eb93616cc5a9e213bfe8e3e0116ac979cb644a"

PAGE_W, PAGE_H = 612, 792

# ---------- خانه‌های نام لاتین ----------
# مختصات واقعی هر مربع، اندازه‌گیری‌شده روی خود قالب (form001_geometry.py). سه ردیف قالب دقیقاً
# هم‌تراز نیستند و فاصله مرکزها یکنواخت نیست؛ پس جدول مستقیم استفاده می‌شود، نه فرمول.
BOX_COUNT = 20
LATIN_BOXES = {
    "first_en": {"cy": 635.95, "top": 646.94, "bottom": 624.97,
        "centers": (74.36, 90.09, 105.97, 121.83, 137.72, 153.61, 169.53, 185.34, 201.28, 217.19, 233.16, 248.98, 264.97, 280.91, 296.80, 312.72, 328.67, 344.59, 360.48, 376.28)},
    "last_en": {"cy": 604.27, "top": 615.25, "bottom": 593.28,
        "centers": (75.20, 90.97, 106.83, 122.66, 138.56, 154.41, 170.17, 186.03, 201.91, 217.59, 233.45, 249.28, 265.02, 280.84, 296.70, 312.41, 328.27, 344.09, 359.84, 375.55)},
    "father_en": {"cy": 572.95, "top": 583.94, "bottom": 561.97,
        "centers": (75.33, 90.97, 106.83, 122.66, 138.39, 154.28, 170.05, 185.91, 201.78, 217.48, 233.34, 249.16, 264.91, 280.72, 296.58, 312.28, 328.14, 343.98, 359.72, 375.42)},
}
LATIN_ROWS = {key: (row["bottom"], row["top"]) for key, row in LATIN_BOXES.items()}

# وسط‌چین شدن «جوهر» حرف، نه پهنای حرف: فاصله مرکز جوهر از مرکز پهنای حرف (pt، برای Helvetica-Bold ۱۲).
# اندازه‌گیری‌شده با رندر ۲۴ برابر؛ در اندازه دیگر متناسب مقیاس می‌شود.
INK_DX = {
    "A": 0.00, "B": 0.15, "C": 0.04, "D": 0.23, "E": 0.19, "F": 0.31, "G": -0.12, "H": -0.02, "I": 0.00,
    "J": -0.31, "K": 0.48, "L": 0.29, "M": 0.00, "N": 0.00, "O": 0.00, "P": 0.23, "Q": 0.00, "R": 0.17,
    "S": 0.00, "T": 0.00, "U": 0.00, "V": 0.00, "W": 0.00, "X": 0.00, "Y": 0.02, "Z": 0.00,
    "'": -0.06, "-": 0.02,
}
CAP_CENTER_EM = 0.359  # مرکز ارتفاع حروف بزرگ بالای خط پایه (۰٫۷۱۸ ÷ ۲)

# ---------- کد ملی (۳-۶-۱ از چپ؛ هر عدد وسط خط خودش) ----------
NID_SEGMENTS = (22.8, 44.9, 67.0, 98.1, 120.2, 142.0, 164.1, 186.2, 208.1, 239.3)
NID_SEG_W = 16.7
NID_BASELINE = 661.0

# ---------- سلول‌های فارسی نام (لبه راست = سمت چپ برچسب) ----------
# مقدار دقیقاً جلوی عنوانش، روی همان خط برچسب (دستور صاحب کار)
FA_ROWS = {
    "first_name": {"right": 575.0, "left": 390.0, "baseline": 639.5},
    "last_name": {"right": 537.5, "left": 390.0, "baseline": 607.5},
    "father": {"right": 560.0, "left": 390.0, "baseline": 576.0},
}

# ---------- نشانی و تماس (مقدار بعد از برچسب انگلیسی) ----------
CONTACT = {
    "address": {"x0": 92.0, "x1": 366.0, "baseline": 530.0},
    "unit": {"x0": 429.0, "x1": 590.0, "baseline": 530.0},
    "city": {"x0": 43.0, "x1": 245.0, "baseline": 511.0},
    "province": {"x0": 278.0, "x1": 390.0, "baseline": 511.0},
    "postal": {"x0": 435.0, "x1": 590.0, "baseline": 511.0},
    "phone": {"x0": 54.0, "x1": 200.0, "baseline": 487.5},
    "home_phone": {"x0": 237.0, "x1": 350.0, "baseline": 487.5},
    "email": {"x0": 382.0, "x1": 590.0, "baseline": 489.0},
}

# ---------- ردیف شناسنامه و تولد ----------
ID_ROW = {
    "birth_number": {"right": 405.0, "left": 351.0, "baseline": 463.0},
    "issue_place": {"right": 301.0, "left": 251.0, "baseline": 463.0},
    "birth_place": {"right": 206.0, "left": 150.0, "baseline": 463.0},
    # تاریخ تولد روی جای خاکستری «روز/ماه/سال»؛ سال چپ، روز راست، مثل راهنمای قالب
    "birth_date": {"x0": 39.0, "x1": 104.0, "baseline": 463.0, "mask": (37.0, 458.5, 105.5, 474.5)},
}

TICK_SIZE = 8.7
GENDER_TICKS = {Gender.MALE: (547.2, 464.7), Gender.FEMALE: (493.0, 464.7)}
RESIDENCE_TICKS = {
    ResidenceType.WORK: (467.5, 440.4),
    ResidenceType.STUDENT: (409.9, 440.4),
    ResidenceType.TOURIST: (323.5, 440.4),
    ResidenceType.J1: (251.5, 440.4),
    ResidenceType.OTHER: (193.9, 440.4),
    ResidenceType.PR_CARD: (467.5, 420.3),
    ResidenceType.CITIZENSHIP: (265.9, 420.3),
}
# «غیره (توضیح دهید)»: توضیح جای خاکستری راهنما را می‌گیرد
RESIDENCE_OTHER = {"right": 173.0, "left": 42.0, "baseline": 441.5, "mask": (132.0, 435.5, 174.5, 447.5)}
# «اخذ از طریق …» روی خط نقطه‌چین هر گزینه
RESIDENCE_BASIS = {
    ResidenceType.PR_CARD: {"right": 377.0, "left": 280.0, "baseline": 420.0},
    ResidenceType.CITIZENSHIP: {"right": 188.0, "left": 108.0, "baseline": 420.0},
}
# تیک‌ها فقط وقتی «نوع اقامت» معتبر باشد؛ فوق دیپلم عمداً بدون تیک است (بند ۱۰۱)
EDUCATION_TICKS = {
    Education.BELOW_DIPLOMA: (531.7, 399.9),
    Education.DIPLOMA: (474.1, 399.9),
    Education.BACHELOR: (531.7, 379.9),
    Education.MASTER: (474.1, 379.9),
    Education.DOCTORATE: (531.7, 359.9),
}
MILITARY_TICKS = {
    Military.ABSENT: (338.4, 399.9),
    Military.DEFERRED: (338.4, 379.9),
    Military.DONE: (338.4, 359.9),
}
# تاریخ و مرز آخرین خروج: ناحیه چپ برچسب
EXIT = {"date": {"x0": 26.0, "baseline": 400.0}, "border": {"right": 124.0, "left": 26.0, "top_baseline": 385.0}}

# ---------- تابعیت خارجی و پناهندگی ----------
FOREIGN = {"tick": (574.5, 313.9), "name_right": 543.0, "name_left": 426.0, "baseline": 315.5}
ASYLUM = {"tick": (574.5, 207.9), "name_right": 541.0, "name_left": 426.0, "baseline": 209.5}
ASYLUM_REASON = {"right": 588.0, "left": 424.0, "top_baseline": 154.0, "bottom": 36.0}
TICK_BIG = 13.1

# ---------- قاب تصویر مدرک اقامت و تاریخ فرم ----------
IMAGE_FRAME = (26.0, 66.0, 412.0, 346.0)  # x0، y0، x1، y1
FORM_DATE = {"x0": 78.0, "x1": 145.0, "baseline": 31.5}
# نام و نام خانوادگی روی نقطه‌چین جلوی «اینجانب» (پایین فرم)؛ جای امضا خالی می‌ماند
DECLARATION_NAME = {"right": 379.0, "left": 302.0, "baseline": 51.5}


# ---------- ابزار رسم ----------

LATIN_FONT_SIZE = 12.0


def latin_layout(key, text, field_label):
    """
    مرکز هر حرف و اندازه حرف. تا ۲۰ حرف: هر حرف وسط مربع خودش (مرکز اندازه‌گیری‌شده همان مربع).
    بیشتر: همه حرف‌ها بین مرکز اولین و آخرین مربع همان ردیف با فاصله کمتر پخش می‌شوند و در صورت نیاز
    اندازه حرف کمی کوچک می‌شود تا حروف پهن به هم نخورند. فاصله بین کلمه‌ها یک جایگاه حساب می‌شود.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    centers = LATIN_BOXES[key]["centers"]
    n = len(text)
    if n > LATIN_MAX_LETTERS:
        raise ValidationError(
            f"«{field_label}» بیش از {LATIN_MAX_LETTERS} حرف است و حتی با فشرده‌نویسی در خانه‌های فرم جا نمی‌شود."
        )
    if n <= BOX_COUNT:
        return list(centers[:n]), LATIN_FONT_SIZE
    first, last = centers[0], centers[-1]
    pitch = (last - first) / (n - 1)
    widest = stringWidth("W", pdfkit.LATIN_FONT_BOLD, LATIN_FONT_SIZE)
    size = LATIN_FONT_SIZE
    if widest > pitch * 0.92:
        size = max(6.0, LATIN_FONT_SIZE * pitch * 0.92 / widest)
    return [first + i * pitch for i in range(n)], size


def _font_for(text, bold=False):
    if text.isascii():
        return pdfkit.LATIN_FONT_BOLD if bold else pdfkit.LATIN_FONT
    return pdfkit.FA_FONT_BOLD if bold else pdfkit.FA_FONT


def _clean(text):
    # نیم‌فاصله بعد از شکل‌دهی حرف جداگانه نمی‌شود؛ در رسم حذف می‌شود تا خانه خالی ظاهر نشود.
    return pdfkit.visual(text).replace("‌", "")


def _draw_in_cell(c, text, x_left, x_right, baseline, size, field_label, max_size=None, align=None, condense_to=None):
    """
    متن را در عرض مجاز می‌نویسد؛ فارسی راست‌چین و لاتین چپ‌چین. اگر جا نشود خطای روشن می‌دهد.
    condense_to (مثلاً ۰٫۶): اگر حتی با کوچک‌ترین اندازه جا نشد، حرف‌ها تا این نسبت باریک می‌شوند
    (فشرده‌نویسی افقی، بدون بریدن متن)؛ برای خط‌های کوتاه مثل نقطه‌چین «اینجانب».
    """
    text = (text or "").strip()
    if not text:
        return
    font = _font_for(text)
    use = pdfkit.fit_size(text, font, min(size, max_size or size), x_right - x_left)
    scale = 1.0
    if use is None and condense_to:
        use = 6.0
        scale = (x_right - x_left) / pdfkit.text_width(text, font, use)
        if scale < condense_to:
            use = None
    if use is None:
        raise ValidationError(f"«{field_label}» در خانه فرم جا نمی‌شود؛ متن را کوتاه‌تر وارد کنید.")
    c.setFont(font, use)
    shaped = _clean(text)
    rtl = pdfkit.has_rtl(text)
    align = align or ("right" if rtl else "left")
    anchor = {"right": x_right, "center": (x_left + x_right) / 2, "left": x_left}[align]
    c.saveState()
    c.translate(anchor, baseline)
    if scale < 1.0:
        c.scale(scale, 1)
    if align == "right":
        c.drawRightString(0, 0, shaped)
    elif align == "center":
        c.drawCentredString(0, 0, shaped)
    else:
        c.drawString(0, 0, shaped)
    c.restoreState()


def _mask(c, box):
    x0, y0, x1, y1 = box
    c.saveState()
    c.setFillColorRGB(1, 1, 1)
    c.setStrokeColorRGB(1, 1, 1)
    c.rect(x0, y0, x1 - x0, y1 - y0, stroke=0, fill=1)
    c.restoreState()


def _tick(c, x, y, size=TICK_SIZE):
    """علامت ضربدر داخل خانه تیک."""
    inset = size * 0.2
    c.saveState()
    c.setStrokeColorRGB(0, 0, 0)
    c.setLineWidth(1.3)
    c.setLineCap(1)
    c.line(x + inset, y + inset, x + size - inset, y + size - inset)
    c.line(x + inset, y + size - inset, x + size - inset, y + inset)
    c.restoreState()


def _persian_name(values):
    """نام و نام خانوادگی فارسی؛ در هر سه جای «اینجانب» فقط همین چاپ می‌شود (دور هشتم)."""
    return f"{values.get('first_name', '')} {values.get('last_name', '')}".strip()


def _display_name(values):
    fa = f"{values.get('first_name', '')} {values.get('last_name', '')}".strip()
    if fa:
        return fa
    return f"{values.get('first_en', '')} {values.get('last_en', '')}".strip().title()


def output_filename(values):
    """«فرم 001 - نام و نام خانوادگی.pdf» از مشخصات اصلاح‌شده و تأییدشده (بند ۱۰۴)."""
    name = _display_name(values) or "بدون نام"
    for ch in '\\/:*?"<>|':
        name = name.replace(ch, " ")
    return f"فرم 001 - {' '.join(name.split())}.pdf"


# ---------- تصویر قاب ----------


def _frame_image(image_bytes, crop):
    """تصویر مدرک اقامت را برای قاب آماده می‌کند: چرخش EXIF، برش نیمه، فشرده‌سازی."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(image_bytes)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            w, h = im.size
            if crop == "top":
                im = im.crop((0, 0, w, h // 2))
            elif crop == "bottom":
                im = im.crop((0, h - h // 2, w, h))
            im.thumbnail((1400, 1400))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=85)
            return out.getvalue(), im.size
    except Exception:
        raise ValidationError("تصویر مدرک اقامت باز نشد؛ تصویر دیگری انتخاب کنید.")


def _draw_frame_image(c, image_bytes, crop):
    from reportlab.lib.utils import ImageReader

    jpeg, (w, h) = _frame_image(image_bytes, crop)
    x0, y0, x1, y1 = IMAGE_FRAME
    _mask(c, (x0, y0, x1, y1))  # جای خاکستری «محل الصاق تصویر» پوشانده می‌شود
    scale = min((x1 - x0) / w, (y1 - y0) / h)
    dw, dh = w * scale, h * scale
    c.drawImage(
        ImageReader(io.BytesIO(jpeg)),
        x0 + ((x1 - x0) - dw) / 2, y0 + ((y1 - y0) - dh) / 2, width=dw, height=dh,
    )


# ---------- ساخت لایه ----------


# ---------- تراز لبه راست قاب (گزارش آزمون دفتر ۱ دسامبر ۲۰۲۶) ----------
# در خود قالب رسمی، خط عمودی راست بلوک بالایی (نام تا ایمیل) حدود ۰٫۶ نقطه عقب‌تر از خط راست ردیف‌های پایینی
# (جنسیت به بعد) است و بالای ردیف جنسیت پله می‌خورد. فایل قالب (و اثر انگشتش) دست نمی‌خورد؛ روی لایه اطلاعات،
# خط راست بلوک بالایی روی همان محور ردیف‌های پایینی می‌آید. اندازه‌گیری با رندر ۱۶ برابر.
EDGE_FIX = {
    "old_x": (593.30, 593.95),   # ستون خط عمودی قدیمی بلوک بالایی (پاک می‌شود)
    "new_x": (594.125, 594.3125),  # محور خط ردیف‌های پایینی
    "y_top": 652.3125, "y_bottom": 480.5625,
    # خط‌های افقی بلوک بالایی (y پایین، y بالا)؛ تا محور جدید کشیده می‌شوند
    "horizontals": ((651.8125, 652.3125), (619.4375, 619.9375), (588.4375, 588.9375), (556.875, 557.375),
                    (542.375, 542.875), (523.5, 524.0), (505.5, 506.0), (480.5625, 481.0625)),
    "extend_from": 593.70, "extend_to": 594.375,
}


def _align_right_edge(c):
    fx = EDGE_FIX
    bands = sorted(fx["horizontals"])
    c.saveState()
    # ۱) خط عمودی قدیمی فقط بین خط‌های افقی پاک می‌شود
    c.setFillColorRGB(1, 1, 1)
    for (_, top), (bottom, _) in zip(bands, bands[1:]):
        c.rect(fx["old_x"][0], top, fx["old_x"][1] - fx["old_x"][0], bottom - top, stroke=0, fill=1)
    # ۲) خط عمودی جدید روی محور ردیف‌های پایینی
    c.setFillColorRGB(0, 0, 0)
    c.rect(fx["new_x"][0], fx["y_bottom"], fx["new_x"][1] - fx["new_x"][0], fx["y_top"] - fx["y_bottom"], stroke=0, fill=1)
    # ۳) خط‌های افقی تا محور جدید می‌رسند
    for bottom, top in bands:
        c.rect(fx["extend_from"], bottom, fx["extend_to"] - fx["extend_from"], top - bottom, stroke=0, fill=1)
    c.restoreState()


def build_overlay(values, residence_image=None, residence_crop="full"):
    from reportlab.pdfgen import canvas

    pdfkit.ensure_fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, PAGE_H), invariant=1, pageCompression=1)
    _align_right_edge(c)
    c.setFillColorRGB(0, 0, 0)
    # قانون اعداد (core/digits.py): مقدار ذخیره‌شده لاتین است؛ روی فرم چاپی عددها فارسی‌اند.
    v = lambda k: display_value(k, (values.get(k) or "").strip())  # noqa: E731

    # کد ملی: رقم‌به‌رقم
    nid = v("national_id")
    if nid:
        digits = list(nid)
        positions = list(NID_SEGMENTS)
        c.setFont(pdfkit.FA_FONT_BOLD, 11)
        for ch, left in zip(digits, positions):
            c.drawCentredString(left + NID_SEG_W / 2, NID_BASELINE, ch)

    # نام‌های لاتین: حرف‌به‌حرف، حروف بزرگ، جوهر هر حرف دقیقاً وسط مربع خودش. بیش از ۲۰ حرف: نزدیک‌تر.
    latin_labels = {"first_en": "نام انگلیسی", "last_en": "نام خانوادگی انگلیسی", "father_en": "نام پدر انگلیسی"}
    for key, row in LATIN_BOXES.items():
        text = v(key).upper()
        centers, size = latin_layout(key, text, latin_labels[key])
        c.setFont(pdfkit.LATIN_FONT_BOLD, size)
        baseline = row["cy"] - CAP_CENTER_EM * size
        for ch, cx in zip(text, centers):
            if ch != " ":
                c.drawCentredString(cx - INK_DX.get(ch, 0.0) * size / LATIN_FONT_SIZE, baseline, ch)

    # نام‌های فارسی
    fa_labels = {"first_name": "نام", "last_name": "نام خانوادگی", "father": "نام پدر"}
    for key, box in FA_ROWS.items():
        _draw_in_cell(c, v(key), box["left"], box["right"], box["baseline"], 12, fa_labels[key])

    # نشانی و تماس
    contact_labels = {
        "address": "نشانی", "unit": "شماره واحد", "city": "شهر", "province": "استان",
        "postal": "کد پستی", "phone": "تلفن همراه", "home_phone": "تلفن منزل", "email": "ایمیل",
    }
    for key, box in CONTACT.items():
        _draw_in_cell(c, v(key), box["x0"], box["x1"], box["baseline"], 10, contact_labels[key], align="left")

    # ردیف شناسنامه و تولد
    for key, label in (("birth_number", "شماره شناسنامه"), ("issue_place", "محل صدور"), ("birth_place", "محل تولد")):
        box = ID_ROW[key]
        _draw_in_cell(c, v(key), box["left"], box["right"], box["baseline"], 10, label, align="right")
    if v("birth_date"):
        box = ID_ROW["birth_date"]
        _mask(c, box["mask"])
        _draw_in_cell(c, v("birth_date"), box["x0"], box["x1"], box["baseline"], 9, "تاریخ تولد", align="center")

    # جنسیت
    if v("gender") in GENDER_TICKS:
        _tick(c, *GENDER_TICKS[v("gender")])

    # نوع اقامت
    rtype = v("residence_type")
    if rtype in RESIDENCE_TICKS:
        _tick(c, *RESIDENCE_TICKS[rtype])
    if rtype == ResidenceType.OTHER and v("residence_other"):
        box = RESIDENCE_OTHER
        _mask(c, box["mask"])
        _draw_in_cell(c, v("residence_other"), box["left"], box["right"], box["baseline"], 9, "توضیح اقامت")
    if rtype in RESIDENCE_BASIS and v("residence_basis"):
        box = RESIDENCE_BASIS[rtype]
        _draw_in_cell(c, v("residence_basis"), box["left"], box["right"], box["baseline"], 9, "نحوه اخذ اقامت")

    # تحصیلات و مشمولیت
    if v("education") in EDUCATION_TICKS:
        _tick(c, *EDUCATION_TICKS[v("education")])
    if v("gender") == Gender.MALE and v("military") in MILITARY_TICKS:
        _tick(c, *MILITARY_TICKS[v("military")])

    # تاریخ و مرز آخرین خروج
    if v("last_exit_date"):
        _draw_in_cell(
            c, v("last_exit_date"), EXIT["date"]["x0"], 124.0, EXIT["date"]["baseline"], 10, "تاریخ آخرین خروج",
            align="left",
        )
    border = v("last_exit_border_printed") or v("last_exit_border")
    if border:
        box = EXIT["border"]
        font = _font_for(border)
        size = 8.0
        lines = pdfkit.wrap_lines(border, font, size, box["right"] - box["left"])
        while len(lines) > 4 and size > 6:
            size -= 0.5
            lines = pdfkit.wrap_lines(border, font, size, box["right"] - box["left"])
        if len(lines) > 4:
            raise ValidationError("نام مرز خروج در خانه فرم جا نمی‌شود؛ کوتاه‌تر وارد کنید.")
        y = box["top_baseline"]
        c.setFont(font, size)
        for line in lines:
            shaped = _clean(line)
            if pdfkit.has_rtl(line):
                c.drawRightString(box["right"], y, shaped)
            else:
                c.drawString(box["left"], y, shaped)
            y -= size + 3

    # در بخش‌های میانی «اینجانب» نام و نام خانوادگی فارسیِ خودِ متقاضی می‌آید؛
    # نام لاتین فقط در خانه‌های لاتین بالای فرم است و هیچ‌وقت جایگزین نام فارسی نمی‌شود (دور هشتم).
    name = _persian_name(values)

    # تابعیت خارجی و پناهندگی: تیک فقط از پاسخ صریح «بله»؛ نام متقاضی مقابل «اینجانب»
    if v("foreign_citizen") == YesNo.YES:
        _tick(c, *FOREIGN["tick"], size=TICK_BIG)
        _draw_in_cell(c, name, FOREIGN["name_left"], FOREIGN["name_right"], FOREIGN["baseline"], 10, "نام متقاضی")
    if v("asylum") == YesNo.YES:
        _tick(c, *ASYLUM["tick"], size=TICK_BIG)
        _draw_in_cell(c, name, ASYLUM["name_left"], ASYLUM["name_right"], ASYLUM["baseline"], 10, "نام متقاضی")
        reason = v("asylum_reason")
        if reason:
            box = ASYLUM_REASON
            font = _font_for(reason)
            size = 10.0
            width = box["right"] - box["left"]
            lines = []
            for paragraph in reason.splitlines() or [""]:
                lines += pdfkit.wrap_lines(paragraph, font, size, width) or [""]
            max_lines = int((box["top_baseline"] - box["bottom"]) // (size + 4)) + 1
            if len(lines) > max_lines:
                raise ValidationError("متن دلیل پناهندگی در خانه فرم جا نمی‌شود؛ کوتاه‌تر وارد کنید.")
            y = box["top_baseline"]
            c.setFont(font, size)
            for line in lines:
                shaped = _clean(line)
                if pdfkit.has_rtl(line):
                    c.drawRightString(box["right"], y, shaped)
                else:
                    c.drawString(box["left"], y, shaped)
                y -= size + 4

    # تصویر مدرک اقامت در قاب سمت چپ
    if residence_image:
        _draw_frame_image(c, residence_image, residence_crop)

    # خط اظهار پایین مستقل است؛ رشتهٔ خالی یعنی هنوز نامی برای این خط قابل چاپ نیست.
    declarant = values.get("bottom_declaration_name", name)
    if declarant:
        box = DECLARATION_NAME
        _draw_in_cell(
            c, declarant, box["left"], box["right"], box["baseline"], 10, "نام اظهارکننده (اینجانب)", condense_to=0.6,
        )

    # تاریخ فرم
    if v("form_date"):
        box = FORM_DATE
        _draw_in_cell(c, v("form_date"), box["x0"], box["x1"], box["baseline"], 10, "تاریخ فرم", align="center")

    c.showPage()
    c.save()
    return buf.getvalue()


def build_pdf(values, residence_image=None, residence_crop="full"):
    """PDF نهایی: قالب رسمی خالی + لایه اطلاعات. بدون قالب معتبر هیچ خروجی ساخته نمی‌شود."""
    template = pdfkit.load_template(TEMPLATE_PATH, TEMPLATE_SHA256)
    overlay = build_overlay(values, residence_image, residence_crop)
    return pdfkit.merge_overlay(template, overlay)


def build_preview_png(values, residence_image=None, residence_crop="full", width=1100):
    return pdfkit.render_png(build_pdf(values, residence_image, residence_crop), width=width)
