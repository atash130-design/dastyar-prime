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
    "dastyar.officialforms",
    "dastyar.finance",
    "dastyar.fulfilment",
    "dastyar.backup",
    # ماژول‌های خدمات (فاز اول: فقط تمدید گذرنامه بزرگسال)
    "dastyar.passport_renewal",
    # رابط کاربری
    "dastyar.web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "dastyar.core.middleware.MembershipMiddleware",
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
                "dastyar.web.context.app_context",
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
        # بدون Kerberos/GSS: اتصال همزمان چند رشته (سرور زنده آزمون مرورگر) با آن گاهی در libpq خطای حافظه می‌داد
        "OPTIONS": {"gssencmode": "disable"},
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
STATICFILES_DIRS = [BASE_DIR / "static"]

LOGIN_URL = "login"
# قفل موقت پس از ورود ناموفق (جواب CTO دور سوم)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_MINUTES = 15
LOGIN_REDIRECT_URL = "today"
LOGOUT_REDIRECT_URL = "login"

# سقف حجم درخواست بارگذاری کمی بیش از سقف ۴۰ مگابایتی فایل
DATA_UPLOAD_MAX_MEMORY_SIZE = 41 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

MIKHAK_URL = "https://mikhak.mfa.gov.ir/form/landing.xhtml"

# مخزن خصوصی فایل‌ها (خارج از مسیر عمومی وب)
# پشتیبان‌ها (پایگاه داده و مدارک) خارج از مخزن خصوصی مدارک و بیرون از پوشه وب نگه داشته می‌شوند.
BACKUP_ROOT = Path(env("DASTYAR_BACKUP_ROOT", str(BASE_DIR / "backups")))
BACKUP_KEEP_DAILY = int(env("DASTYAR_BACKUP_KEEP_DAILY", "14"))
PRIVATE_MEDIA_ROOT = Path(env("DASTYAR_PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))

# خواندن متن چاپی گذرنامه روی سرور با Tesseract نصب‌شده روی هاست (تصمیم ۱۴ دسامبر ۲۰۲۶).
# اگر Tesseract با زبان fas و eng نباشد، خودکار خاموش می‌ماند. DASTYAR_SERVER_OCR=0 آن را خاموش می‌کند.
PASSPORT_SERVER_OCR = env_bool("DASTYAR_SERVER_OCR", True)
TESSERACT_CMD = env("DASTYAR_TESSERACT_CMD", "")
TESSDATA_PREFIX = env("DASTYAR_TESSDATA_PREFIX", "")
# خواندن اختیاری با هوش مصنوعی (dastyar/documents/ai_reader.py). فقط وقتی کار می‌کند که ANTHROPIC_API_KEY روی هاست
# تنظیم شده باشد؛ کلید هرگز در کد یا پایگاه داده نمی‌آید.
AI_READING = env_bool("DASTYAR_AI_READING", True)
AI_READING_MODEL = env("DASTYAR_AI_MODEL", "claude-opus-5-6")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# امنیت نشست
SESSION_COOKIE_AGE = int(env("DASTYAR_SESSION_AGE_SECONDS", str(8 * 60 * 60)))
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
