# dastyar-prime
دستیار من — سامانه تحت وب دفتر حقوقی و کنسولی (تمدید گذرنامه)

## اسناد
- معماری: `architecture-v1.3.md`
- چک‌لیست الزامات: `architecture-checklist-v1.4.md`
- نقشه ساخت: `docs/build-plan.md`
- گزارش آزمون‌ها: `docs/acceptance-report.md`
- موارد باز: `docs/open-items.md`

## نصب و اجرا (محیط توسعه)

پیش‌نیاز: Python 3.12+ و PostgreSQL 14+

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # مقادیر را تنظیم کنید
set -a && source .env && set +a
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## اجرای آزمون‌ها

```bash
python manage.py test tests
```
