"""
تحلیل متن چاپی صفحه مشخصات گذرنامه (passport_viz). متن‌ها خروجی واقعی Tesseract روی گذرنامه «ساختگی»
(نام و شماره‌ها خیالی) هستند، با متن درهم ستون دیگر صفحه در انتهای هر سطر.
"""
import datetime

from django.test import SimpleTestCase

from dastyar.documents.passport_viz import parse_viz

LATIN = """ISLAMIC REPUBLIC OF IRAN - PASSPORT aoli,38 + oul oMwl $5 9g0>
Surname: AHMADI Sarezl ((Silsils eb
Father's Name: REZA Lo, 1) eb
Place of Birth: TEHRAN oles by Je"""

FA_A = """شماره ملی: ۰۱ ۹-۲۳۴۵۶۷-۰ 8 ۲۵5500۲۳۱۱۵۰
نام پدر: رضا ۸ :۱۱۵۳۵ ۴۳۵۲۳۵۳۶
تاریخ تولد: ۱۳۶۹/۰۲/۲۰ 0 ۱۸۷ 20 :۵:۳۳
محل تولد: تهران ۲۴۳۱۳۸۱۸ :8۵:۲۲
شماره شناسنامه: ۴۸۲۱ 0 ۱۱۸۷ 16 :معا"""

FA_B = """شماره ملی: ۰۱ ٩۹-۲۳۴۵۶۷-۲۰ 68 ۲35500۲۱۱۵
نام پدر: رضا ۸ :۱۵۲۵ ۲۵۲۳۵۲۶
تاریخ تولد: ۱۳۶۹/۰۲/۳۰ 0 ۱۸۸۷۷ 20 :۵:۳۳
محل تولد: تهران ۳۳۸۵۲ :۰۶۵۱۲۲۳
شماره شناسنامه: ۷۴۸۲۱ 0 ۱۸۷۷/۴ 16 نصا"""

BIRTH = datetime.date(1990, 5, 20)  # = ۱۳۶۹/۰۲/۳۰


class RealOcrOutputTests(SimpleTestCase):
    def test_trailing_text_of_the_other_column_is_ignored(self):
        v = parse_viz(LATIN, [FA_A, FA_A], BIRTH)
        self.assertEqual(v["father"], "رضا")
        self.assertEqual(v["father_en"], "REZA")
        self.assertEqual(v["birth_place"], "تهران")
        self.assertEqual(v["birth_number"], "4821")

    def test_disagreeing_reads_leave_birth_number_empty_and_wrong_dates_are_never_proposed(self):
        v = parse_viz(LATIN, [FA_A, FA_B], BIRTH)
        self.assertEqual((v["father"], v["birth_place"]), ("رضا", "تهران"))
        self.assertNotIn("birth_number", v)  # ۴۸۲۱ در برابر ۷۴۸۲۱
        self.assertNotIn("national_id", v)  # ناخوانا
        self.assertEqual(v["birth_date"], "1369/02/30")  # فقط خواندنی که با تاریخ گذرنامه می‌خواند

    def test_no_birth_date_without_a_matching_read(self):
        self.assertNotIn("birth_date", parse_viz("", [FA_A, FA_A], BIRTH))
        self.assertNotIn("birth_date", parse_viz("", [FA_B, FA_B], None))

    def test_national_id_groups_and_checksum(self):
        ok = "کد ملی: ۰۰۱-۲۳۴۵۶۷-۹ عاد0"
        rev = "کد ملی: ۹-۲۳۴۵۶۷-۰۰۱"
        bad = "کد ملی: ۰۰۱-۲۳۴۵۶۷-۸"
        self.assertEqual(parse_viz("", [ok, rev])["national_id"], "0012345679")
        self.assertNotIn("national_id", parse_viz("", [bad, bad]))

    def test_label_before_value_in_reversed_lines(self):
        self.assertEqual(parse_viz("", ["رضا :نام پدر", "رضا :نام پدر"])["father"], "رضا")

    def test_latin_father_name_stops_at_mixed_case_text(self):
        self.assertEqual(parse_viz("Father's Name: ALI REZA Lo", [])["father_en"], "ALI REZA")
        self.assertNotIn("father_en", parse_viz("Father's Name: Lo, 1)", []))
