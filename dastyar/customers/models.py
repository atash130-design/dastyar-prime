"""مشتریان: هر مشتری متعلق به یک دفتر است."""

import uuid

from django.db import models

from dastyar.core.models import Office


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    office = models.ForeignKey(Office, on_delete=models.PROTECT, related_name="customers")
    # چهار مشخصه تشکیل پرونده (فصل ۶.۳)
    first_name_fa = models.CharField("نام فارسی", max_length=100)
    last_name_fa = models.CharField("نام خانوادگی فارسی", max_length=100)
    first_name_en = models.CharField("نام انگلیسی", max_length=100)
    last_name_en = models.CharField("نام خانوادگی انگلیسی", max_length=100)
    phone_mobile = models.CharField("تلفن همراه", max_length=32, blank=True)
    phone_home = models.CharField("تلفن منزل", max_length=32, blank=True)
    email = models.EmailField("ایمیل", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مشتری"
        verbose_name_plural = "مشتریان"
        indexes = [models.Index(fields=["office", "last_name_en"])]

    def __str__(self):
        return f"{self.first_name_fa} {self.last_name_fa}"
