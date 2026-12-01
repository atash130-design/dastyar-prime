"""
فهرست خدمات در کد (نقطه توسعه).

هر ماژول خدمت یک ServiceDefinition ثبت می‌کند. هسته مشترک فقط از این
قرارداد استفاده می‌کند و منطق اختصاصی هیچ خدمتی را نمی‌شناسد.
افزودن خدمت جدید = افزودن ماژول جدید که تعریف خودش را ثبت کند؛ هسته تغییر نمی‌کند.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class WorkflowStatus:
    code: str
    title: str


@dataclass(frozen=True)
class Workflow:
    """گردش کار اختصاصی هر خدمت: وضعیت‌ها به ترتیب، وضعیت آغاز و وضعیت پایان."""

    statuses: tuple
    initial: str
    closed: str
    # انتقال‌های مجاز: {از: (به، ...)}. اگر خالی باشد فقط وضعیت بعدی مجاز است.
    transitions: dict = field(default_factory=dict)

    def codes(self):
        return [s.code for s in self.statuses]

    def title_of(self, code):
        for s in self.statuses:
            if s.code == code:
                return s.title
        raise KeyError(code)

    def allowed_next(self, current):
        if self.transitions:
            return tuple(self.transitions.get(current, ()))
        codes = self.codes()
        i = codes.index(current)
        return (codes[i + 1],) if i + 1 < len(codes) else ()


@dataclass(frozen=True)
class ServiceDefinition:
    code: str
    title: str
    workflow: Workflow
    # کد مدارکی که در هیچ نسخه الگو نباید اختیاری شوند یا «لازم نیست» بگیرند.
    protected_documents: frozenset = frozenset()
    # الگوی پیشنهادی شروع مدارک (داده، نه کد ثابت پرونده‌ها). هر دفتر الگوی خودش را منتشر می‌کند.
    suggested_documents: tuple = ()
    # پنل اختصاصی خدمت در زبانه «مشخصات و فرم»: callable(request, membership, case) -> (template, context)
    profile_panel: object = None
    # تعرفه‌های مصوب خدمت (مرجع نمایش؛ هر خدمت مستقل از دیگری). هر آیتم: kind، title، amount، currency، optional.
    # تغییر تعرفه مصوب بدون تأیید مجاز نیست؛ پس فقط در کد و با تأیید تغییر می‌کند.
    tariffs: tuple = ()
    # شرط‌های ورود به یک وضعیت: {کد وضعیت: callable(case) -> فهرست متن خطا}. فقط شرطی که معماری گفته (مثلاً ارسال واقعی بسته).
    status_guards: dict = field(default_factory=dict)
    # کدهای مدرکی که برای این پرونده نشان داده نمی‌شوند: callable(case) -> مجموعه کد (مثلاً مدرک مخصوص آقایان برای خانم‌ها)
    hidden_documents: object = None


_REGISTRY = {}


def register(definition):
    if definition.code in _REGISTRY and _REGISTRY[definition.code] is not definition:
        raise ValueError(f"Service code already registered: {definition.code}")
    _REGISTRY[definition.code] = definition
    return definition


def unregister(code):
    """فقط برای آزمون‌ها (مثلاً خدمت فرضی آزمون A25)."""
    _REGISTRY.pop(code, None)


def get(code):
    try:
        return _REGISTRY[code]
    except KeyError:
        raise LookupError(f"Unknown service: {code}")


def all_definitions():
    return dict(_REGISTRY)
