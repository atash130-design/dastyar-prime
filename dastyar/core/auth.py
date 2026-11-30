"""
ورود به سامانه: قفل موقت پس از تلاش‌های ناموفق.

ورود دومرحله‌ای در فاز اول ساخته نمی‌شود (جواب CTO دور سوم). برای افزودنش بعداً،
یک مرحله دوم بعد از LockoutAuthenticationForm اضافه می‌شود و این بخش تغییر نمی‌کند.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import LoginAttempt


def _normalize(username):
    return (username or "").strip().lower()


def _window():
    return timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)


def locked_until(username):
    """اگر حساب قفل است زمان پایان قفل، وگرنه None."""
    name = _normalize(username)
    now = timezone.now()
    last_success = (
        LoginAttempt.objects.filter(username=name, succeeded=True).values_list("created_at", flat=True).first()
    )
    failures = LoginAttempt.objects.filter(
        username=name, succeeded=False, blocked=False, created_at__gte=now - _window()
    )
    if last_success:
        failures = failures.filter(created_at__gt=last_success)
    recent = list(failures.values_list("created_at", flat=True)[: settings.LOGIN_MAX_FAILURES])
    if len(recent) < settings.LOGIN_MAX_FAILURES:
        return None
    until = recent[0] + _window()
    return until if until > now else None


def _ip(request):
    return request.META.get("REMOTE_ADDR") if request is not None else None


def record(request, username, succeeded, blocked=False):
    LoginAttempt.objects.create(
        username=_normalize(username)[:150], succeeded=succeeded, blocked=blocked, ip_address=_ip(request)
    )


class LockoutAuthenticationForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "نام کاربری یا رمز عبور درست نیست.",
        "inactive": "این حساب غیرفعال است.",
        "locked": "به دلیل ورودهای ناموفق پشت‌سرهم، این حساب تا {minutes} دقیقه دیگر قفل است.",
    }

    def clean(self):
        username = self.cleaned_data.get("username")
        until = locked_until(username)
        if until is not None:
            record(self.request, username, succeeded=False, blocked=True)
            minutes = max(1, int((until - timezone.now()).total_seconds() // 60) + 1)
            raise ValidationError(self.error_messages["locked"].format(minutes=minutes), code="locked")
        try:
            cleaned = super().clean()
        except ValidationError:
            record(self.request, username, succeeded=False)
            raise
        record(self.request, username, succeeded=True)
        return cleaned
