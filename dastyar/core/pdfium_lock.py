"""
PDFium (pypdfium2) تحت چند درخواست هم‌زمان ایمن نیست: دو رشته که هم‌زمان PDF باز یا رندر کنند، حافظه را خراب
می‌کنند (در آزمون سرور زنده با «malloc(): unaligned tcache chunk» و Abort دیده شد). همه کار با pypdfium2 در اپ
از این قفل عبور می‌کند؛ فقط باز کردن، رندر و بستن داخل قفل است، ذخیره PNG و فشرده‌سازی بیرون از آن انجام می‌شود.
"""

import threading

PDFIUM_LOCK = threading.RLock()
