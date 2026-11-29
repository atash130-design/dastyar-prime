"""
تنظیمات سامانه «دستیار من».

همه مقادیر حساس و وابسته به میزبان از متغیرهای محیطی خوانده می‌شوند
تا سامانه روی هر میزبان استاندارد قابل نصب باشد (میزبان هنوز تعیین نشده است).
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DASTYAR_DEBUG", False)

SECRET_KEY = env("DASTYAR_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        # فقط برای محیط توسعه محلی؛ در محیط واقعی باید متغیر محیطی تنظیم شود.
        SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
    else:
        raise ImproperlyConfigured("DASTYAR_SECRET_KEY must be set when DEBUG is off.")

ALLOWED_HOSTS = [h for h in env("DASTYAR_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # هسته مشترک
    "dastyar.core",
    "dastyar.services",
    "dastyar.customers",
    "dastyar.cases",
    "dastyar.documents",
    # ماژول‌های خدمات (فاز اول: فقط تمدید گذرنامه بزرگسال)
    "dastyar.passport_renewal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# بانک اطلاعاتی: فقط PostgreSQL (فناوری مصوب).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DASTYAR_DB_NAME", "dastyar"),
        "USER": env("DASTYAR_DB_USER", "dastyar"),
        "PASSWORD": env("DASTYAR_DB_PASSWORD", ""),
        "HOST": env("DASTYAR_DB_HOST", "localhost"),
        "PORT": env("DASTYAR_DB_PORT", "5432"),
        "ATOMIC_REQUESTS": True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# زبان فارسی و راست‌به‌چپ
LANGUAGE_CODE = "fa"
TIME_ZONE = env("DASTYAR_TIME_ZONE", "America/Toronto")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# مخزن خصوصی فایل‌ها (خارج از مسیر عمومی وب)
PRIVATE_MEDIA_ROOT = Path(env("DASTYAR_PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# امنیت نشست
SESSION_COOKIE_AGE = int(env("DASTYAR_SESSION_AGE_SECONDS", str(8 * 60 * 60)))
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
