"""
زیرساخت مشترک فرم‌های رسمی (معماری ۸.۳): هر خدمت فرم‌های خودش را با این قرارداد ثبت می‌کند.
فرم ۰۰۱ تنها فرم فاز اول است، ولی تنها ساختار ممکن نیست.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    section: str
    required: bool = True
    choices: tuple = ()
    ltr: bool = False
    long: bool = False
    help: str = ""
    # عددی: لاتین ذخیره می‌شود، فارسی نمایش داده می‌شود (core/digits.py). شماره گذرنامه عددی نیست.
    numeric: bool = False


@dataclass(frozen=True)
class FormDefinition:
    code: str
    title: str
    template_label: str  # نسخه قالب رسمی، مثل «۲۰۲۲»
    sections: tuple  # ((کد بخش، عنوان، توضیح), ...)
    fields: tuple  # FieldSpec ها به ترتیب
    # تابع‌های اختصاصی هر فرم
    visible_fields: object = None  # (data) -> set of keys
    validate: object = None  # (data) -> {key: message}
    suggest: object = None  # (case, data) -> {key: (value, source, needs_review)}
    extra: dict = field(default_factory=dict)

    def field(self, key):
        for f in self.fields:
            if f.key == key:
                return f
        raise KeyError(key)


_FORMS = {}


def register(definition):
    _FORMS[definition.code] = definition
    return definition


def get(code):
    return _FORMS[code]
