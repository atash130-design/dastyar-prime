"""
تولید PDF فرم ۰۰۱ (صفحه اول، قالب ۲۰۲۲) روی قالب رسمی خالی — چک‌لیست بندهای ۴۱ تا ۴۶ و ۷۴ و ۱۰۲ تا ۱۰۴.

- کاغذ Letter (۶۱۲×۷۹۲ pt) و مقیاس ۱۰۰٪؛ هیچ تغییر اندازه‌ای انجام نمی‌شود.
- قالب باید دقیقاً همان فایل تأییدشده باشد (اثر انگشت)؛ وگرنه فرم ساخته نمی‌شود.
- نام انگلیسی حرف‌به‌حرف در ۲۰ خانه، با حروف بزرگ؛ کد ملی رقم‌به‌رقم.
- تیک فقط از پاسخ صریح؛ هیچ تیکی حدس زده نمی‌شود. «فوق دیپلم» تیک رسمی ندارد.
- محل امضا و نام مقابل امضا خالی می‌ماند.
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
BOX_COUNT = 20
BOX_LEFT0 = 67.5
BOX_PITCH = 15.895
BOX_W = 13.0
LATIN_ROWS = {"first_en": (625.25, 647.25), "last_en": (593.5, 615.5), "father_en": (562.25, 584.25)}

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

FIRST_CENTER = BOX_LEFT0 + BOX_W / 2
LAST_CENTER = BOX_LEFT0 + (BOX_COUNT - 1) * BOX_PITCH + BOX_W / 2
LATIN_FONT_SIZE = 12.0


def latin_layout(text, field_label):
    """
    مرکز هر حرف و اندازه حرف. تا ۲۰ حرف: هر حرف وسط خانه خودش (مثل قبل).
    بیشتر: همه حرف‌ها بین مرکز اولین و آخرین خانه با فاصله کمتر پخش می‌شوند و در صورت نیاز
    اندازه حرف کمی کوچک می‌شود تا حروف پهن به هم نخورند. فاصله بین کلمه‌ها یک جایگاه حساب می‌شود.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    n = len(text)
    if n > LATIN_MAX_LETTERS:
        raise ValidationError(
            f"«{field_label}» بیش از {LATIN_MAX_LETTERS} حرف است و حتی با فشرده‌نویسی در خانه‌های فرم جا نمی‌شود."
        )
    if n <= BOX_COUNT:
        return [FIRST_CENTER + i * BOX_PITCH for i in range(n)], LATIN_FONT_SIZE
    pitch = (LAST_CENTER - FIRST_CENTER) / (n - 1)
    widest = stringWidth("W", pdfkit.LATIN_FONT_BOLD, LATIN_FONT_SIZE)
    size = LATIN_FONT_SIZE
    if widest > pitch * 0.92:
        size = max(6.0, LATIN_FONT_SIZE * pitch * 0.92 / widest)
    return [FIRST_CENTER + i * pitch for i in range(n)], size


def _font_for(text, bold=False):
    if text.isascii():
        return pdfkit.LATIN_FONT_BOLD if bold else pdfkit.LATIN_FONT
    return pdfkit.FA_FONT_BOLD if bold else pdfkit.FA_FONT


def _clean(text):
    # نیم‌فاصله بعد از شکل‌دهی حرف جداگانه نمی‌شود؛ در رسم حذف می‌شود تا خانه خالی ظاهر نشود.
    return pdfkit.visual(text).replace("‌", "")


def _draw_in_cell(c, text, x_left, x_right, baseline, size, field_label, max_size=None, align=None):
    """متن را در عرض مجاز می‌نویسد؛ فارسی راست‌چین و لاتین چپ‌چین. اگر جا نشود خطای روشن می‌دهد."""
    text = (text or "").strip()
    if not text:
        return
    font = _font_for(text)
    use = pdfkit.fit_size(text, font, min(size, max_size or size), x_right - x_left)
    if use is None:
        raise ValidationError(f"«{field_label}» در خانه فرم جا نمی‌شود؛ متن را کوتاه‌تر وارد کنید.")
    c.setFont(font, use)
    shaped = _clean(text)
    rtl = pdfkit.has_rtl(text)
    align = align or ("right" if rtl else "left")
    if align == "right":
        c.drawRightString(x_right, baseline, shaped)
    elif align == "center":
        c.drawCentredString((x_left + x_right) / 2, baseline, shaped)
    else:
        c.drawString(x_left, baseline, shaped)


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


def build_overlay(values, residence_image=None, residence_crop="full"):
    from reportlab.pdfgen import canvas

    pdfkit.ensure_fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(PAGE_W, PAGE_H), invariant=1, pageCompression=1)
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

    # نام‌های لاتین: حرف‌به‌حرف، حروف بزرگ. بیش از ۲۰ حرف: حروف نزدیک‌تر نوشته می‌شوند تا جا شود.
    for key, (y0, y1) in LATIN_ROWS.items():
        text = v(key).upper()
        centers, size = latin_layout(text, {"first_en": "نام انگلیسی", "last_en": "نام خانوادگی انگلیسی", "father_en": "نام پدر انگلیسی"}[key])
        c.setFont(pdfkit.LATIN_FONT_BOLD, size)
        for ch, cx in zip(text, centers):
            if ch != " ":
                c.drawCentredString(cx, (y0 + y1) / 2 - size * 0.35, ch)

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

    # تابعیت خارجی و پناهندگی: تیک فقط از پاسخ صریح «بله»؛ نام متقاضی مقابل «اینجانب»
    name = _display_name(values)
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

    # «اینجانب …»: نام و نام خانوادگی متقاضی؛ فقط محل امضا خالی می‌ماند (دستور صاحب کار، بند ۷۴)
    if name:
        box = DECLARATION_NAME
        _draw_in_cell(c, name, box["left"], box["right"], box["baseline"], 10, "نام متقاضی (اینجانب)")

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
