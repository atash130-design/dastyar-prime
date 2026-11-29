"""
بررسی فایل ورودی: فقط عکس و PDF، حداکثر ۴۰ مگابایت.
نوع فایل از محتوای واقعی تشخیص داده می‌شود، نه از پسوند یا نام.
"""

import hashlib
import secrets

from django.core.exceptions import ValidationError

MAX_FILE_SIZE = 40 * 1024 * 1024

# (پسوند ذخیره، نوع محتوا)
_PDF = (".pdf", "application/pdf")
_JPEG = (".jpg", "image/jpeg")
_PNG = (".png", "image/png")
_WEBP = (".webp", "image/webp")
_HEIC = (".heic", "image/heic")

_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}

SHORT_ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def detect_type(head):
    if head.startswith(b"%PDF-"):
        return _PDF
    if head.startswith(b"\xff\xd8\xff"):
        return _JPEG
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return _PNG
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return _WEBP
    if head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return _HEIC
    return None


def inspect_upload(uploaded):
    """اعتبارسنجی و خواندن مشخصات فایل. خروجی: (پسوند، نوع، حجم، sha256)."""
    size = uploaded.size
    if size is None or size == 0:
        raise ValidationError("فایل خالی است.")
    if size > MAX_FILE_SIZE:
        raise ValidationError("حجم فایل بیش از ۴۰ مگابایت است.")
    uploaded.seek(0)
    head = uploaded.read(32)
    detected = detect_type(head)
    if detected is None:
        raise ValidationError("فقط فایل عکس (JPG، PNG، HEIC، WEBP) یا PDF مجاز است.")
    uploaded.seek(0)
    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    extension, content_type = detected
    return extension, content_type, size, digest.hexdigest()


def new_short_id():
    return "".join(secrets.choice(SHORT_ID_ALPHABET) for _ in range(6))
