"""
هسته مشترک: دفاتر (مستأجرها)، عضویت و نقش‌ها، تم شخصی و سابقه اقدامات.

هیچ نام شخصی در این ماژول تعریف نمی‌شود؛ نقش‌ها فقط با عنوان هستند.
"""

import uuid

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models


class Office(models.Model):
    """هر دفتر یک مستأجر مستقل است."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField("عنوان دفتر", max_length=200)
    is_active = models.BooleanField("فعال", default=True)
    # نشانی‌های برگه لیبل UPS؛ خود دفتر وارد می‌کند. هیچ نشانی‌ای از پیش ساخته یا حدس زده نمی‌شود.
    ship_from_address = models.TextField("نشانی فرستنده (دفتر)", blank=True)
    ship_to_address = models.TextField("نشانی گیرنده بسته اولیه (واشنگتن)", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "دفتر"
        verbose_name_plural = "دفاتر"

    def __str__(self):
        return self.title


class Role(models.TextChoices):
    """سه نقش مصوب. نقش «مدیر کل سامانه» هنوز پیشنهادی است و ساخته نشده."""

    OFFICE_RESPONSIBLE = "office_responsible", "مسئول دفتر"
    MANAGER = "manager", "مدیر"
    COLLEAGUE = "colleague", "همکار"


class Membership(models.Model):
    """عضویت یک حساب در یک دفتر با یک نقش."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships")
    role = models.CharField("نقش", max_length=32, choices=Role.choices)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عضویت"
        verbose_name_plural = "عضویت‌ها"
        constraints = [
            models.UniqueConstraint(fields=["office", "user"], name="uniq_membership_office_user"),
            # تصمیم CTO برای فاز اول: هر کاربر فقط عضو فعال یک دفتر است.
            # ساختار داده چنددفتره می‌ماند؛ برای فعال‌کردن آن فقط این قید برداشته می‌شود.
            models.UniqueConstraint(
                fields=["user"], condition=models.Q(is_active=True), name="uniq_active_membership_per_user"
            ),
        ]

    def __str__(self):
        return f"{self.get_role_display()} — {self.office}"

    @property
    def has_full_office_access(self):
        return self.role in (Role.OFFICE_RESPONSIBLE, Role.MANAGER)


hex_color = RegexValidator(r"^#[0-9A-Fa-f]{6}$", "رنگ باید کد HEX شش‌رقمی باشد، مثل #176A5B.")

# تم پیش‌فرض = تم اپ قدیمی: سبز با تناژهای متفاوت و کرمی (docs/palette-change-2026-11-28.md).
DEFAULT_THEME = {
    "primary": "#176A5B",  # سبز
    "background": "#F4F6F5",  # پس‌زمینه روشن
    "text": "#243D42",  # متن
}

# رنگی که در پالت اپ نیست و به‌عنوان تم هم انتخاب نمی‌شود.
EXCLUDED_THEME_COLORS = frozenset({"#E8795B"})


class UserTheme(models.Model):
    """تم شخصی هر کاربر؛ روی ظاهر سایر کاربران و چاپ فرم رسمی اثر ندارد."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="theme")
    primary = models.CharField(max_length=7, default=DEFAULT_THEME["primary"], validators=[hex_color])
    background = models.CharField(max_length=7, default=DEFAULT_THEME["background"], validators=[hex_color])
    text = models.CharField(max_length=7, default=DEFAULT_THEME["text"], validators=[hex_color])

    class Meta:
        verbose_name = "تم شخصی"
        verbose_name_plural = "تم‌های شخصی"

    def reset(self):
        self.primary = DEFAULT_THEME["primary"]
        self.background = DEFAULT_THEME["background"]
        self.text = DEFAULT_THEME["text"]


class ActionLog(models.Model):
    """سابقه اقدامات: حساب، نقش، زمان و اقدام. فقط افزودنی است."""

    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="action_logs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    role = models.CharField(max_length=32, choices=Role.choices, blank=True)
    action = models.CharField("اقدام", max_length=64)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "سابقه اقدام"
        verbose_name_plural = "سابقه اقدامات"
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("سابقه اقدامات قابل ویرایش نیست.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("سابقه اقدامات قابل حذف نیست.")


class LoginAttempt(models.Model):
    """ثبت همه تلاش‌های ورود (جواب CTO دور سوم). رمز عبور هرگز ثبت نمی‌شود."""

    username = models.CharField(max_length=150, db_index=True)
    succeeded = models.BooleanField()
    # تلاش در زمان قفل بودن حساب؛ در شمارش تلاش‌های ناموفق حساب نمی‌شود تا قفل بی‌پایان نشود.
    blocked = models.BooleanField(default=False)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "تلاش ورود"
        verbose_name_plural = "تلاش‌های ورود"
        ordering = ["-created_at"]
