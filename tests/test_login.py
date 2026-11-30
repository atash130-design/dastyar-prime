"""قفل موقت ورود (جواب CTO دور سوم؛ A17)."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dastyar.core.models import LoginAttempt

from . import factories as f

PASSWORD = "x-Test-Pass-123"


class LoginLockoutTests(TestCase):
    def setUp(self):
        self.m = f.responsible(f.office())
        self.username = self.m.user.username

    def login(self, password, username=None):
        return self.client.post(reverse("login"), {"username": username or self.username, "password": password})

    def test_correct_login_works_and_is_recorded(self):
        r = self.login(PASSWORD)
        self.assertRedirects(r, reverse("today"))
        self.assertTrue(LoginAttempt.objects.filter(username=self.username, succeeded=True).exists())

    def test_locked_after_five_failures_even_with_right_password(self):
        for _ in range(5):
            self.assertContains(self.login("wrong"), "درست نیست")
        r = self.login(PASSWORD)
        self.assertContains(r, "قفل است")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(LoginAttempt.objects.filter(succeeded=False, blocked=False).count(), 5)

    def test_unlocks_after_fifteen_minutes(self):
        for _ in range(5):
            self.login("wrong")
        later = timezone.now() + timedelta(minutes=16)
        with mock.patch("django.utils.timezone.now", return_value=later):
            self.assertRedirects(self.login(PASSWORD), reverse("today"))

    def test_four_failures_then_success_resets(self):
        for _ in range(4):
            self.login("wrong")
        self.assertRedirects(self.login(PASSWORD), reverse("today"))
        self.client.logout()
        for _ in range(4):
            self.login("wrong")
        self.assertRedirects(self.login(PASSWORD), reverse("today"))

    def test_username_case_does_not_bypass_lock(self):
        for _ in range(5):
            self.login("wrong", username=self.username.upper())
        self.assertContains(self.login(PASSWORD), "قفل است")

    def test_unknown_username_also_locked_without_revealing_existence(self):
        for _ in range(5):
            r = self.login("wrong", username="no-such-user")
            self.assertContains(r, "نام کاربری یا رمز عبور درست نیست")
        self.assertContains(self.login("wrong", username="no-such-user"), "قفل است")

    def test_password_never_stored(self):
        self.login("secret-wrong-pass")
        for a in LoginAttempt.objects.values():
            self.assertNotIn("secret-wrong-pass", str(a))
