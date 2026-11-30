# دستیار من (dastyar-prime)

سامانه تحت وب فارسی و راست‌به‌چپ برای دفتر حقوقی و کنسولی. فاز اول: **تمدید گذرنامه بزرگسال** و **صفحه اول فرم ۰۰۱**.
پشته مصوب: Python، Django ۵٫۲، PostgreSQL ۱۶ (ماژولار یکپارچه). همه خواندن مدارک روی دستگاه کاربر انجام می‌شود و هیچ مدرکی برای پردازش به سرویس بیرونی نمی‌رود.

> **فقط داده آزمایشی.** این مخزن و اجرای نمایشی هیچ مدرک یا مشخصات واقعی ندارند؛ در محیط توسعه هرگز مدرک واقعی بارگذاری نکنید.

## اجرای سریع (محیط آزمایشی)

پیش‌نیاز: Python ۳٫۱۳ (یا ۳٫۱۲)، PostgreSQL ۱۶ با ابزارهای `pg_dump`، `pg_restore`، `psql`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

پایگاه داده (یک بار):

```bash
sudo -u postgres psql -c "CREATE USER dastyar WITH PASSWORD 'dastyar' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE dastyar OWNER dastyar;"
```

متغیرهای محیطی (برای آزمایش؛ برای هاست واقعی `docs/operations.md` را ببینید):

```bash
export DASTYAR_DEBUG=1
export DASTYAR_DB_HOST=127.0.0.1
export DASTYAR_DB_PASSWORD=dastyar
```

ساخت جدول‌ها، دفتر نمایشی و اجرا:

```bash
python manage.py migrate
python manage.py seed_demo --yes-this-is-a-test-environment
python manage.py runserver
```

سپس `http://127.0.0.1:8000/login/` را باز کنید. حساب‌های آزمایشی (رمز همه: `demo-Pass-2026`):

| نام کاربری | نقش |
|---|---|
| `demo-office-responsible` | مسئول دفتر (تأیید مراحل و داده، دسترسی کامل) |
| `demo-manager` | مدیر (درصد سهم، تسویه، دسترسی کامل) |
| `demo-colleague` | همکار (فقط پرونده‌های محول‌شده؛ بدون دسترسی مالی) |

## آزمون‌ها

```bash
PGSSLMODE=disable python manage.py test --noinput
```

`PGSSLMODE=disable` فقط برای آزمون روی پایگاه داده محلی است: بدون آن، در آزمون‌های مرورگر (سرور زنده چندرشته‌ای) گاهی کتابخانه libpq با خطای حافظه می‌افتاد. روی هاست واقعی ارتباط امن با پایگاه داده را خاموش نکنید.

آزمون مرورگر واقعی (خواندن OCR، زوم) به Chromium و Playwright نیاز دارد و اگر نباشند رد می‌شود (skip). گزارش پذیرش: `docs/acceptance-report.md`.

## ساختار

| بخش | کار |
|---|---|
| `dastyar/core` | دفتر، نقش‌ها، دسترسی، سابقه اقدامات، ورود، قانون اعداد |
| `dastyar/services` | فهرست خدمات در کد (گردش کار، تعرفه، شرط‌های وضعیت) |
| `dastyar/customers`, `cases` | مشتری، پرونده، شماره‌گذاری، جلوگیری از تکرار |
| `dastyar/documents` | الگوی مدارک، بارگذاری امن، خواندن MRZ و نشانی گواهینامه، خروجی JPG |
| `dastyar/officialforms`, `passport_renewal` | فرم ۰۰۱، PDF رسمی، خدمت تمدید گذرنامه |
| `dastyar/finance` | هزینه‌ها، پرداخت مشتری، تسویه دوطرفه |
| `dastyar/fulfilment` | رسید میخک، ارسال UPS، رفع نقص، پیگیری، صفحه‌های چاپ |
| `dastyar/backup` | پشتیبان، بازیابی آزمایشی، بایگانی پرونده بسته‌شده |
| `dastyar/web`, `templates`, `static` | رابط کاربری فارسی |

## مستندات

- `architecture-v1.3.md`، `architecture-checklist-v1.4.md`: معماری و چک‌لیست مصوب.
- `docs/cto-answers*.md`: جواب‌های CTO (هر دور).
- `docs/open-items.md`: تفسیرها و سؤال‌های باز.
- `docs/build-plan.md`: قدم‌های ساخت و وضعیت هر کدام.
- `docs/acceptance-report.md`: گزارش ۲۵ آزمون پذیرش.
- `docs/operations.md`: راه‌اندازی روی هاست، پشتیبان، بازیابی.

## آنچه فقط دفتر می‌تواند آزمون کند

A09 (خواندن روی مدرک واقعی)، A12 (مقایسه PDF چاپی با نمونه واقعی)، A21 (ظاهر در محیط واقعی)، تأیید ۵۹ مرز، و مبلغ اضافه فوری. تا آن موقع «آزمایش‌نشده» می‌مانند.
