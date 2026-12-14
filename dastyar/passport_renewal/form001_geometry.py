"""
اندازه‌گیری مختصات واقعی مربع‌های نام لاتین از روی خود قالب رسمی.

سه ردیف قالب دقیقاً هم‌تراز نیستند (تا حدود ۱٫۲ نقطه)، پس مرکز هر مربع جداگانه اندازه‌گیری و در
`form001_pdf.LATIN_BOXES` ثبت شده است. اگر قالب عوض شود، این تابع جدول را دوباره می‌سازد و آزمون
(tests/test_form001_boxes.py) فرق جدول با قالب را می‌گیرد:

    python manage.py shell -c "from dastyar.passport_renewal import form001_geometry as g; print(g.table_literal())"
"""

import io

SCALE = 16
# ناحیه نام‌ها (pt): چپ، پایین، راست، بالا
AREA = (60.0, 555.0, 392.0, 655.0)
# بازه تقریبی هر ردیف برای پیدا کردن خط‌های افقی: (پایین، بالا)
ROW_HINTS = {"first_en": (625.0, 647.0), "last_en": (593.4, 615.3), "father_en": (562.0, 584.0)}


def render_area(source):
    """رندر ناحیه نام‌ها؛ source مسیر فایل PDF یا بایت‌های PDF است."""
    import pypdfium2 as pdfium

    from dastyar.core.pdfium_lock import PDFIUM_LOCK

    left, bottom, right, top = AREA
    with PDFIUM_LOCK:  # pdfium هم‌زمان ایمن نیست
        pdf = pdfium.PdfDocument(bytes(source) if isinstance(source, (bytes, bytearray)) else str(source))
        try:
            page = pdf[0]
            image = page.render(
                scale=SCALE, crop=(left, bottom, 612 - right, 792 - top), rev_byteorder=False,
            ).to_pil()
        finally:
            pdf.close()
    return image.convert("L")


def _x_pt(px):
    return AREA[0] + px / SCALE


def _y_pt(py):
    return AREA[3] - py / SCALE


def detect(source):
    """خروجی: {ردیف: {"centers": [۲۰ مرکز x]، "top": ، "bottom": ، "cy": }} به نقطه."""
    im = render_area(source)
    px = im.load()
    width, height = im.size
    out = {}
    for key, (y0, y1) in ROW_HINTS.items():
        ya, yb = int((AREA[3] - (y1 - 4)) * SCALE), int((AREA[3] - (y0 + 4)) * SCALE)
        runs, cur = [], None
        for x in range(width):
            dark = sum(1 for y in range(ya, yb, 4) if px[x, y] < 200)
            if dark / ((yb - ya) / 4) > 0.35:
                cur = [x, x] if cur is None else [cur[0], x]
            elif cur is not None:
                runs.append(cur)
                cur = None
        if cur is not None:
            runs.append(cur)
        edges = [_x_pt((a + b + 1) / 2) for a, b in runs]
        if len(edges) < 40:
            raise RuntimeError(f"{key}: خط‌های عمودی مربع‌ها پیدا نشد ({len(edges)})")
        boxes = [(edges[2 * i], edges[2 * i + 1]) for i in range(20)]
        # خط‌های افقی بالا و پایین، وسط مربع ششم
        bl, br = boxes[5]
        xs = range(int((bl + 3 - AREA[0]) * SCALE), int((br - 3 - AREA[0]) * SCALE))
        rows = [
            _y_pt(y) for y in range(int((AREA[3] - y1 - 3) * SCALE), int((AREA[3] - y0 + 3) * SCALE))
            if sum(1 for x in xs if px[x, y] < 215) >= len(xs) * 0.4
        ]
        groups = []
        for r in rows:
            if not groups or groups[-1][-1] - r > 0.6:
                groups.append([r])
            else:
                groups[-1].append(r)
        lines = [(g[0] + g[-1]) / 2 for g in groups]
        top = min(lines, key=lambda v: abs(v - y1))
        bottom = min(lines, key=lambda v: abs(v - y0))
        out[key] = {
            "centers": [(a + b) / 2 for a, b in boxes],
            "top": top,
            "bottom": bottom,
            "cy": (top + bottom) / 2,
        }
    return out


def table_literal(pdf_path=None):
    from . import form001_pdf as fp

    data = detect(pdf_path or fp.TEMPLATE_PATH)
    lines = ["LATIN_BOXES = {"]
    for key, row in data.items():
        centers = ", ".join(f"{c:.2f}" for c in row["centers"])
        lines.append(f'    "{key}": {{"cy": {row["cy"]:.2f}, "top": {row["top"]:.2f}, "bottom": {row["bottom"]:.2f},')
        lines.append(f'        "centers": ({centers})}},')
    lines.append("}")
    return "\n".join(lines)
