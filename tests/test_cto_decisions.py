"""آزمون جواب‌های CTO: عضویت یک‌دفتره و تشخیص مشتری تکراری با کد ملی (A03، A10)."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from dastyar.core.models import Membership, Role
from dastyar.customers.operations import find_possible_duplicates
from dastyar.customers.validators import is_valid_national_id

from . import factories as f


class SingleOfficeMembershipTests(TestCase):
    def test_user_cannot_be_active_member_of_two_offices(self):
        o1, o2 = f.office(), f.office()
        m = f.colleague(o1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Membership.objects.create(office=o2, user=m.user, role=Role.COLLEAGUE)


class NationalIdTests(TestCase):
    def test_check_digit(self):
        valid = f.national_id(123456789)
        self.assertTrue(is_valid_national_id(valid))
        wrong = valid[:9] + str((int(valid[9]) + 1) % 10)
        self.assertFalse(is_valid_national_id(wrong))
        self.assertFalse(is_valid_national_id("12345"))
        self.assertFalse(is_valid_national_id("1111111111"))

    def test_persian_digits_accepted(self):
        valid = f.national_id(123456789)
        persian = valid.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        self.assertTrue(is_valid_national_id(persian))

    def test_model_rejects_invalid_and_normalizes(self):
        o = f.office()
        c = f.customer(o)
        valid = f.national_id(345678912)
        c.national_id = valid[:9] + str((int(valid[9]) + 1) % 10)
        with self.assertRaises(ValidationError):
            c.full_clean()
        c.national_id = valid.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        c.full_clean()
        c.save()
        c.refresh_from_db()
        self.assertEqual(c.national_id, valid)


class DuplicateCustomerTests(TestCase):
    def setUp(self):
        self.o = f.office()
        self.resp = f.responsible(self.o)
        self.c = f.customer(self.o, "EPSILON")
        self.c.national_id = f.national_id(222333444)
        self.c.phone_mobile = "416-555-0100"
        self.c.save()

    def test_match_by_national_id(self):
        kind, found = find_possible_duplicates(self.resp, national_id=self.c.national_id)
        self.assertEqual((kind, found), ("national_id", [self.c]))

    def test_match_by_phone_and_surname_when_no_national_id(self):
        kind, found = find_possible_duplicates(self.resp, phone="(416) 555 0100", last_name="epsilon")
        self.assertEqual((kind, found), ("phone_last_name", [self.c]))

    def test_other_office_never_matched(self):
        other = f.office()
        kind, found = find_possible_duplicates(f.responsible(other), national_id=self.c.national_id)
        self.assertEqual((kind, found), (None, []))

    def test_colleague_cannot_search(self):
        with self.assertRaises(PermissionDenied):
            find_possible_duplicates(f.colleague(self.o), national_id=self.c.national_id)

    def test_national_id_unique_per_office_only(self):
        dup = f.customer(self.o)
        dup.national_id = self.c.national_id
        with self.assertRaises(IntegrityError), transaction.atomic():
            dup.save()
        other = f.customer(f.office())
        other.national_id = self.c.national_id
        other.save()
