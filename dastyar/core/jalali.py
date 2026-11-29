"""تبدیل تاریخ میلادی به شمسی و نمایش ارقام فارسی (بدون وابستگی خارجی)."""

PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)


def to_persian_digits(value):
    return str(value).translate(PERSIAN_DIGITS)


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + g_d_m[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_text(d):
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return to_persian_digits(f"{jd} {MONTHS[jm - 1]} {jy}")


def jalali_numeric(d):
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return to_persian_digits(f"{jy}/{jm:02d}/{jd:02d}")
