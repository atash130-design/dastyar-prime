"""
تحلیل MRZ (ICAO 9303 TD3). نمونه رسمی مستند ICAO با کشور خیالی «Utopia» (UTO) و نام خیالی؛ هیچ مدرک واقعی نیست.
قاعده: هیچ مقداری ساخته نمی‌شود؛ تصحیح OCR فقط با رقم کنترل درست پذیرفته می‌شود.
"""

import datetime
import random
import string

from django.test import SimpleTestCase

from dastyar.documents import mrz

L1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
L2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
TODAY = datetime.date(2026, 11, 29)


def parse(l1=L1, l2=L2):
    return mrz.parse_td3(l1, l2, today=TODAY)


class CheckDigitTests(SimpleTestCase):
    def test_icao_specimen_check_digits(self):
        self.assertEqual(mrz.check_digit("L898902C3"), "6")
        self.assertEqual(mrz.check_digit("740812"), "2")
        self.assertEqual(mrz.check_digit("120415"), "9")
        self.assertEqual(mrz.check_digit("ZE184226B<<<<<"), "1")
        self.assertEqual(mrz.check_digit(L2[0:10] + L2[13:20] + L2[21:43]), "0")

    def test_filler_is_zero_and_letters_start_at_ten(self):
        self.assertEqual((mrz.char_value("<"), mrz.char_value("A"), mrz.char_value("Z"), mrz.char_value("7")), (0, 10, 35, 7))


class ValidReadingTests(SimpleTestCase):
    def test_specimen_is_valid_and_fields_are_exact(self):
        r = parse()
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.surname, r.given_names), ("ERIKSSON", "ANNA MARIA"))
        self.assertEqual((r.passport_number, r.nationality, r.issuer), ("L898902C3", "UTO", "UTO"))
        self.assertEqual((r.birth_date, r.sex, r.expiry_date), (datetime.date(1974, 8, 12), "F", datetime.date(2012, 4, 15)))
        self.assertEqual(r.personal_number, "ZE184226B")
        self.assertTrue(all(r.checks.values()))
        self.assertEqual(r.errors, [])

    def test_whitespace_lowercase_and_noise_characters_are_cleaned(self):
        r = parse(" " + L1.lower() + " ", L2[:10] + " " + L2[10:].lower() + "\n")
        self.assertTrue(r.valid, r.errors)

    def test_trailing_fillers_misread_as_letters_in_line_one(self):
        r = parse(L1.replace("<<<<<<<<<<<<<<<<<<<", "KKKKKKKKKKKKKKKKKKK"), L2)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.given_names, "ANNA MARIA")

    def test_a_single_misread_filler_after_the_given_names_is_not_part_of_the_name(self):
        r = parse(L1[:-3] + "L<<", L2)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.given_names, "ANNA MARIA")

    def test_longer_text_after_the_given_names_makes_the_names_unreliable(self):
        r = parse(L1[:-8] + "MARKUS<<", L2)
        self.assertFalse(r.names_reliable)
        self.assertFalse(r.valid)

    def test_dates_use_sensible_centuries(self):
        r = parse()
        self.assertLess(r.birth_date.year, 2000)  # ۷۴ بعد از امروز (۲۶) نیست ⇒ ۱۹۷۴
        self.assertEqual(r.expiry_date.year, 2012)


class OcrErrorHandlingTests(SimpleTestCase):
    def test_letters_in_numeric_positions_are_corrected_only_because_the_check_digit_confirms(self):
        # O به‌جای ۰ در تاریخ تولد و S به‌جای ۵ در تاریخ انقضا
        l2 = L2[:13] + "7408I2" + L2[19:21] + "I2O4I59" + L2[28:]
        l2 = L2[:13] + L2[13:19].replace("1", "I") + L2[19:21] + L2[21:27].replace("1", "I").replace("0", "O") + L2[27:]
        r = parse(L1, l2)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.birth_date, datetime.date(1974, 8, 12))

    def test_a_wrong_digit_is_never_corrected_by_guessing(self):
        bad = L2[:8] + "8" + L2[9:]  # شماره گذرنامه L898902C8 به‌جای C3
        r = parse(L1, bad)
        self.assertFalse(r.valid)
        self.assertTrue(any("شماره گذرنامه" in e for e in r.errors))
        self.assertFalse(r.checks["passport_number"])

    def test_wrong_check_digit_makes_the_whole_reading_invalid(self):
        for pos in (9, 19, 27, 43):
            digit = str((int(L2[pos]) + 1) % 10)
            r = parse(L1, L2[:pos] + digit + L2[pos + 1:])
            self.assertFalse(r.valid, pos)

    def test_a_dropped_filler_is_repaired_because_the_check_digits_confirm_it(self):
        dropped = L2[:40] + L2[41:]  # یک «<» از پرکننده‌های شماره شخصی افتاده (۴۳ نویسه)
        self.assertEqual((len(dropped), L2[40]), (43, "<"))
        r = parse(L1, dropped)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.line2, L2)

    def test_a_dropped_real_character_is_never_invented_back(self):
        dropped = L2[:34] + L2[35:]  # یکی از «۲»های شماره شخصی افتاده؛ فقط پرکننده «<» قابل بازسازی است
        self.assertEqual(L2[34], "2")
        r = parse(L1, dropped)
        self.assertFalse(r.valid)  # پیش از اصلاح، تعمیر نادرست این خط را «معتبر» می‌کرد

    def test_an_extra_filler_is_removed_when_the_check_digits_confirm(self):
        extra = L2[:38] + "<" + L2[38:]  # یک «<» اضافه در پرکننده‌ها (۴۵ نویسه)
        self.assertEqual(len(extra), 45)
        r = parse(L1, extra)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual(r.line2, L2)

    def test_two_different_valid_repairs_are_ambiguous_and_rejected_not_guessed(self):
        from unittest import mock

        def build(number, dob, sex, expiry, personal):
            n = number.ljust(9, "<")
            p = personal.ljust(14, "<")
            body = n + mrz.check_digit(n) + "UTO" + dob + mrz.check_digit(dob) + sex + expiry + mrz.check_digit(expiry) \
                + p + mrz.check_digit(p)
            return body + mrz.check_digit(body[0:10] + body[13:20] + body[21:43])

        other = build("AB1234567", "850301", "M", "300101", "1234567890")
        self.assertTrue(parse(L1, other).valid)
        self.assertNotEqual(other, L2)
        with mock.patch.object(mrz, "_candidates", lambda line: {L2, other}):
            line, score = mrz.best_line2("x" * 45)
            self.assertEqual((line, score), (None, mrz.AMBIGUOUS))
            r = parse(L1, "x" * 45)
        self.assertFalse(r.valid)
        self.assertTrue(any("بیش از یک تفسیر" in e for e in r.errors))

    def test_the_personal_number_check_digit_is_required(self):
        wrong = L2[:42] + "7" + L2[43:]  # رقم کنترل شماره شخصی غلط
        r = parse(L1, wrong)
        self.assertFalse(r.checks["personal_number"])
        self.assertFalse(r.valid)

    def test_a_much_too_short_or_long_line_is_not_accepted(self):
        for l2 in ("", "L898902C36UTO7408122F", L2 + "<<<<<<<<<<"):
            r = parse(L1, l2)
            self.assertFalse(r.valid, l2)
            self.assertTrue(r.errors)

    def test_names_without_the_double_filler_are_not_reliable_and_the_reading_is_not_valid(self):
        r = parse("P<UTOERIKSSON<ANNA<MARIA<<<<<<<<<<<<<<<<<<<<", L2)
        self.assertFalse(r.names_reliable)
        self.assertFalse(r.valid)  # نام‌ها قابل‌اعتماد نیست ⇒ پیشنهادی ساخته نمی‌شود

    def test_digits_inside_names_are_ocr_letters_not_new_characters(self):
        r = parse("P<UTOER1KSS0N<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", L2)
        self.assertEqual((r.surname, r.given_names), ("ERIKSSON", "ANNA MARIA"))  # ۱→I و ۰→O


class NeverAcceptsGarbageTests(SimpleTestCase):
    def test_random_noise_is_never_a_valid_reading(self):
        rnd = random.Random(20261129)
        alphabet = string.ascii_uppercase + string.digits + "<"
        accepted = 0
        for _ in range(4000):
            n = rnd.choice((43, 44, 45))
            junk2 = "".join(rnd.choice(alphabet) for _ in range(n))
            junk1 = "P<UTO" + "".join(rnd.choice(string.ascii_uppercase + "<") for _ in range(39))
            accepted += parse(junk1, junk2).valid
        self.assertEqual(accepted, 0)

    def test_random_digit_noise_with_plausible_shape_is_still_rejected(self):
        rnd = random.Random(7)
        accepted = 0
        for _ in range(4000):
            body = "".join(rnd.choice(string.digits) for _ in range(6))
            line2 = "".join(rnd.choice(string.ascii_uppercase + string.digits) for _ in range(9)) + str(rnd.randrange(10)) \
                + "IRN" + body + str(rnd.randrange(10)) + "M" + body + str(rnd.randrange(10)) \
                + "<" * 14 + "<" + str(rnd.randrange(10))
            accepted += parse(L1, line2).valid
        # هر چهار رقم کنترل باید اتفاقی درست باشد: شانس ۱۰^-۴ برای هر خط؛ در ۴۰۰۰ خط حداکثر چند مورد
        self.assertLessEqual(accepted, 3)


class FindLinesTests(SimpleTestCase):
    def test_pairs_are_found_in_noisy_text(self):
        text = "REPUBLIC OF UTOPIA\nsome label\n" + L1 + "\n" + L2 + "\nfooter"
        pairs = mrz.find_mrz_lines(text)
        self.assertEqual(len(pairs), 1)
        self.assertTrue(mrz.parse_td3(*pairs[0], today=TODAY).valid)

    def test_no_pair_in_unrelated_text(self):
        self.assertEqual(mrz.find_mrz_lines("hello world\nthis is not a passport"), [])
        self.assertEqual(mrz.find_mrz_lines(""), [])


def make_line2(number, personal, dob="650421", expiry="300115"):
    """خط ۲ با رقم‌های کنترل درست برای شماره‌های خیالی."""
    number = number.ljust(9, "<")
    personal = personal.ljust(14, "<")
    body = (number + mrz.check_digit(number) + "UTO" + dob + mrz.check_digit(dob) + "M"
            + expiry + mrz.check_digit(expiry) + personal + mrz.check_digit(personal))
    comp = mrz.check_digit(body[0:10] + body[13:20] + body[21:43])
    return body + comp


class IdFieldOcrCorrectionTests(SimpleTestCase):
    """docs/cto-answers-14.md D1: O→0 و I→1 روی شماره گذرنامه و شماره شخصی، فقط با رقم کنترل درست."""

    TRUE = make_line2("X10203040", "0012345678")

    def test_truth_line_is_valid(self):
        r = parse(L1, self.TRUE)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.passport_number, r.personal_number), ("X10203040", "0012345678"))

    def test_letter_o_and_i_in_passport_number_are_corrected(self):
        for misread in ("XI0203040", "X1O203040", "X10203O40", "XIO203040"):
            r = parse(L1, self.TRUE.replace("X10203040", misread, 1))
            self.assertTrue(r.valid, (misread, r.errors))
            self.assertEqual(r.passport_number, "X10203040")

    def test_letter_o_and_i_in_personal_number_are_corrected(self):
        for misread in ("O012345678", "00I2345678"):
            r = parse(L1, self.TRUE[:28] + misread + self.TRUE[38:])
            self.assertTrue(r.valid, (misread, r.errors))
            self.assertEqual(r.personal_number, "0012345678")

    def test_ambiguous_corrections_are_rejected_not_guessed(self):
        # با چند حرف مشکوک، رقم کنترل ممکن است بیش از یک تفسیر را تأیید کند؛ حدس زده نمی‌شود
        r = parse(L1, self.TRUE[:28] + "OOI2345678" + self.TRUE[38:])
        self.assertFalse(r.valid)

    def test_genuine_letters_o_and_i_are_kept(self):
        real = make_line2("OI12345AB", "OIAB")
        r = parse(L1, real)
        self.assertTrue(r.valid, r.errors)
        self.assertEqual((r.passport_number, r.personal_number), ("OI12345AB", "OIAB"))

    def test_correction_that_does_not_fix_the_check_digit_is_rejected(self):
        # حرف O به جای ۰ + رقم کنترل خراب: هیچ تصحیحی همه رقم‌ها را درست نمی‌کند
        bad = list(self.TRUE.replace("X10203040", "XIO2O3O4O", 1))
        bad[9] = str((int(bad[9]) + 3) % 10)
        r = parse(L1, "".join(bad))
        self.assertFalse(r.valid)
        # مقدار تصحیح‌نشده و نامعتبر هرگز نتیجه معتبر نیست
        self.assertEqual(r.passport_number, "XIO2O3O4O")
