"""
خواندن نشانی گواهینامه انتاریو (چک‌لیست ۲۵، ۲۶، ۷۰). همه متن‌ها و نشانی‌ها خیالی‌اند؛ هیچ مدرک واقعی در کار نیست.
"""

import datetime

from django.test import SimpleTestCase

from dastyar.documents import licence


def parse(*lines):
    return licence.parse_licence_text("\n".join(lines))


class AddressParsingTests(SimpleTestCase):
    def test_plain_address_city_province_postal(self):
        r = parse("DRIVER'S LICENCE", "A1234-56789-01234", "RAD,SAMPLE", "123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "DOB 1985/03/01")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit, r.city, r.province, r.postal),
                         ("123 EXAMPLE AVE", "", "TORONTO", "ON", "M5V 2T6"))
        self.assertEqual(r.birth_date, datetime.date(1985, 3, 1))

    def test_postal_code_on_its_own_line(self):
        r = parse("55 SAMPLE RD", "NORTH YORK ON", "M2N 1A1")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.city, r.postal), ("55 SAMPLE RD", "NORTH YORK", "M2N 1A1"))

    def test_unit_only_with_a_label_or_hash(self):
        for line, street, unit in (("123 EXAMPLE AVE UNIT 4", "123 EXAMPLE AVE", "4"),
                                   ("123 EXAMPLE AVE APT 12B", "123 EXAMPLE AVE", "12B"),
                                   ("123 EXAMPLE AVE SUITE 300", "123 EXAMPLE AVE", "300"),
                                   ("123 EXAMPLE AVE #7", "123 EXAMPLE AVE", "7"),
                                   ("# 7 123 EXAMPLE AVE", "123 EXAMPLE AVE", "7")):
            r = parse(line, "TORONTO ON M5V 2T6")
            self.assertTrue(r.valid, (line, r.errors))
            self.assertEqual((r.address, r.unit), (street, unit), line)

    def test_unit_on_its_own_line_above_or_below_street(self):
        r = parse("123 EXAMPLE AVE", "UNIT 4", "TORONTO ON M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit), ("123 EXAMPLE AVE", "4"))

    def test_unit_is_never_guessed_from_the_street_number(self):
        r = parse("4-123 EXAMPLE AVE", "TORONTO ON M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.address, r.unit), ("4-123 EXAMPLE AVE", ""))

    def test_ocr_confusions_in_postal_code_are_fixed_only_when_the_pattern_then_fits(self):
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6".replace("M5V 2T6", "M5V 2TG"))  # G در جایگاه رقم → 6
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.postal, "M5V 2T6")
        r = parse("123 EXAMPLE AVE", "TORONTO ON MSV 2T6")  # S در جایگاه رقم → 5
        self.assertEqual(r.postal, "M5V 2T6")
        r = parse("123 EXAMPLE AVE", "TORONTO ON X5V 2T6")  # حرف اول انتاریو نیست
        self.assertFalse(r.valid)

    def test_zero_for_o_in_province(self):
        r = parse("123 EXAMPLE AVE", "TORONTO 0N M5V 2T6")
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.province, "ON")


class RejectionTests(SimpleTestCase):
    def test_nothing_is_invented_from_unrelated_text(self):
        for text in ("", "HELLO WORLD", "DRIVER'S LICENCE\nA1234-56789-01234\nDOB 1985/03/01"):
            r = licence.parse_licence_text(text)
            self.assertFalse(r.valid)
            self.assertEqual((r.address, r.city, r.postal), ("", "", ""))

    def test_other_province_is_not_accepted(self):
        r = parse("123 EXAMPLE AVE", "CALGARY AB M5V 2T6")
        self.assertFalse(r.valid)

    def test_missing_street_line_is_rejected(self):
        self.assertFalse(parse("TORONTO ON M5V 2T6").valid)

    def test_street_line_without_a_number_is_rejected(self):
        self.assertFalse(parse("SAMPLE NAME", "TORONTO ON M5V 2T6").valid)

    def test_dob_only_next_to_its_label_and_must_be_a_real_date(self):
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "ISS 2020/05/05", "EXP 2028/03/01")
        self.assertIsNone(r.birth_date)
        r = parse("123 EXAMPLE AVE", "TORONTO ON M5V 2T6", "DOB 1985/02/30")
        self.assertIsNone(r.birth_date)
