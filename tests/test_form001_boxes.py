"""
جای حروف نام لاتین دقیقاً وسط مربع‌های قالب رسمی (A12).
اندازه‌گیری واقعی: جوهر هر حرف روی رندر ۱۶ برابر با مرکز همان مربع (از خط‌های خود قالب) مقایسه می‌شود.
"""

import string

from django.test import SimpleTestCase

from dastyar.passport_renewal import form001_geometry as geo
from dastyar.passport_renewal import form001_pdf as fp

SCALE = geo.SCALE
ROWS = ("first_en", "last_en", "father_en")
# حروفی که دم یا برآمدگی دارند و مرکز ارتفاع جوهرشان کمی با حروف تخت فرق دارد (Q دم دارد)
VERTICAL_TOLERANCE = {"Q": 0.40, "J": 0.25, "G": 0.25}


def ink_boxes(pdf_bytes, blank):
    """برای هر ردیف و هر مربع: مرکز و کناره‌های جوهر (pt) با اختلاف رندر پر و رندر خالی قالب."""
    from PIL import ImageChops

    filled = geo.render_area(pdf_bytes)
    diff = ImageChops.difference(filled, blank).point(lambda p: 255 if p > 60 else 0)
    px = diff.load()
    out = {}
    for key in ROWS:
        row = fp.LATIN_BOXES[key]
        ya = int((geo.AREA[3] - row["top"]) * SCALE)
        yb = int((geo.AREA[3] - row["bottom"]) * SCALE)
        boxes = []
        for cx in row["centers"]:
            xa = int((cx - 6.4 - geo.AREA[0]) * SCALE)
            xb = int((cx + 6.4 - geo.AREA[0]) * SCALE)
            xs, ys = [], []
            for y in range(ya + 6, yb - 6, 1):
                for x in range(xa, xb):
                    if px[x, y]:
                        xs.append(x)
                        ys.append(y)
            if not xs:
                boxes.append(None)
                continue
            left, right = geo._x_pt(min(xs)), geo._x_pt(max(xs) + 1)
            top, bottom = geo._y_pt(min(ys)), geo._y_pt(max(ys) + 1)
            boxes.append({"cx": (left + right) / 2, "cy": (top + bottom) / 2, "left": left, "right": right,
                          "top": top, "bottom": bottom})
        out[key] = boxes
    return out


class TableMatchesTemplateTests(SimpleTestCase):
    def test_measured_table_equals_a_fresh_measurement_of_the_template(self):
        fresh = geo.detect(fp.TEMPLATE_PATH)
        for key in ROWS:
            row = fp.LATIN_BOXES[key]
            self.assertEqual(len(row["centers"]), 20)
            for stored, now in zip(row["centers"], fresh[key]["centers"]):
                self.assertAlmostEqual(stored, now, delta=0.06, msg=key)
            self.assertAlmostEqual(row["cy"], fresh[key]["cy"], delta=0.06, msg=key)

    def test_rows_really_are_not_aligned_so_one_formula_would_be_wrong(self):
        firsts = [fp.LATIN_BOXES[k]["centers"][0] for k in ROWS]
        self.assertGreater(max(firsts) - min(firsts), 0.8)


class LettersSitInTheMiddleOfTheirBoxTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.blank = geo.render_area(fp.TEMPLATE_PATH)

    def render(self, first, last, father):
        # نام فارسی کوتاه برای خط «اینجانب» پایین فرم (نام لاتین بلند آن‌جا جا نمی‌شود)
        values = {"first_en": first, "last_en": last, "father_en": father, "first_name": "علی", "last_name": "رضایی"}
        return ink_boxes(fp.build_pdf(values), self.blank)

    def test_every_letter_a_to_z_is_centered_in_its_box(self):
        alphabet = string.ascii_uppercase  # ۲۶ حرف در دو دسته ≤ ۲۰
        first, second = alphabet[:20], alphabet[20:] + "ABCDEFGHIJKLMN"[:14]
        measured = []
        for names in ((first, first[::-1], first), (second, second[::-1], second)):
            boxes = self.render(*names)
            for key, text in zip(ROWS, names):
                row = fp.LATIN_BOXES[key]
                for i, ch in enumerate(text):
                    ink = boxes[key][i]
                    self.assertIsNotNone(ink, (key, i, ch))
                    dx = ink["cx"] - row["centers"][i]
                    dy = ink["cy"] - row["cy"]
                    measured.append((key, i, ch, dx, dy))
                    self.assertLessEqual(abs(dx), 0.12, (key, i, ch, round(dx, 3)))
                    self.assertLessEqual(abs(dy), VERTICAL_TOLERANCE.get(ch, 0.18), (key, i, ch, round(dy, 3)))
        self.assertEqual(len(measured), 3 * 40)
        self.assertLess(sum(abs(m[3]) for m in measured) / len(measured), 0.06)  # میانگین انحراف افقی

    def test_letters_never_touch_the_box_borders(self):
        names = ("WWWWWWWWWWWWWWWWWWWW", "MMMMMMMMMMMMMMMMMMMM", "WMWMWMWMWMWMWMWMWMWM")  # پهن‌ترین‌ها
        boxes = self.render(*names)
        for key in ROWS:
            row = fp.LATIN_BOXES[key]
            for i, ink in enumerate(boxes[key]):
                half = 6.6  # نصف عرض داخلی مربع (حدود ۱۳٫۲)
                left_gap = ink["left"] - (row["centers"][i] - half)
                right_gap = (row["centers"][i] + half) - ink["right"]
                self.assertGreater(left_gap, 0.9, (key, i))
                self.assertGreater(right_gap, 0.9, (key, i))
                self.assertGreater(row["top"] - ink["top"], 3.0, (key, i))
                self.assertGreater(ink["bottom"] - row["bottom"], 3.0, (key, i))

    def test_previous_single_formula_would_have_been_off_by_up_to_a_point(self):
        # ثابت‌کردن علت: فرمول قدیمی یک مرکز مشترک (۷۴٫۰ + ۱۵٫۸۹۵ × i) برای هر سه ردیف بود
        worst = max(
            abs(fp.LATIN_BOXES[k]["centers"][i] - (74.0 + 15.895 * i)) for k in ROWS for i in range(20)
        )
        self.assertGreater(worst, 1.0)
