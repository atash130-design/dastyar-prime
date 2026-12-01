"""تعریف خدمت تمدید گذرنامه بزرگسال — تنها خدمت فعال فاز اول."""

from dastyar.services.registry import ServiceDefinition, Workflow, WorkflowStatus

SERVICE_CODE = "passport-renewal-adult"
MILITARY_CODE = "military_service"

# هفت وضعیت مصوب (فصل ۶.۱). ثبت رسید و انتظار صدور اقدام میانی‌اند، نه وضعیت.
WORKFLOW = Workflow(
    statuses=(
        WorkflowStatus("new", "جدید"),
        WorkflowStatus("awaiting_documents", "در انتظار مدارک"),
        WorkflowStatus("documents_complete", "تکمیل مدارک"),
        WorkflowStatus("ready_form_001", "آماده فرم ۰۰۱"),
        WorkflowStatus("ready_mikhak", "آماده ثبت میخک"),
        WorkflowStatus("sent", "ارسال‌شده"),
        WorkflowStatus("closed", "بسته‌شده"),
    ),
    initial="new",
    closed="closed",
)

# الزام عکس و مدرک اقامت با تنظیمات دور زده نمی‌شود (فصل ۷.۳).
PROTECTED_DOCUMENTS = frozenset({"residence", "photo_2x2"})

# الگوی پیشنهادی شروع — docs/documents-final-list.md (ترتیب نمایش).
# هر دفتر از روی آن نسخه ۱ الگوی خودش را منتشر می‌کند و بعداً می‌تواند نسخه جدید منتشر کند.
SUGGESTED_DOCUMENTS = (
    {"code": "passport_bio_page", "title": "صفحه مشخصات گذرنامه", "required": True, "multi_page": False},
    {"code": "birth_certificate", "title": "شناسنامه (همه صفحات)", "required": True, "multi_page": True},
    {"code": "residence", "title": "مدرک اقامت", "required": True, "multi_page": True},
    {"code": "photo_2x2", "title": "عکس پرسنلی ۲×۲", "required": True, "multi_page": False},
    {"code": "exit_stamp_page", "title": "صفحه مهر خروج", "required": False, "multi_page": False},
    {"code": "national_card", "title": "کارت ملی", "required": False, "multi_page": True},
    {"code": "photo_id", "title": "مدرک عکس‌دار / گواهینامه رانندگی", "required": False, "multi_page": True},
    # فقط برای متقاضی مرد نشان داده می‌شود (جواب CTO، گزارش آزمون دفتر ۱ دسامبر، مورد ۵)
    {"code": MILITARY_CODE, "title": "مدرک پایان خدمت / معافیت دائم (آقایان)", "required": False, "multi_page": True},
)

def _profile_panel(request, membership, case):
    from .views import form001_panel

    return form001_panel(request, membership, case)


def _form_guard(case):
    """نسخه تأییدشده فرم ۰۰۱ شرط عبور از «آماده فرم ۰۰۱» است؛ ذخیره پیش‌نویس کافی نیست (جواب CTO دور ۱۵، مورد ۱۹)."""
    from dastyar.officialforms.models import FormVersion

    from .form001 import FORM_CODE

    if FormVersion.objects.filter(case=case, form_code=FORM_CODE).exists():
        return []
    return ["برای عبور از «آماده فرم ۰۰۱» باید نسخه تأییدشده فرم ۰۰۱ داشته باشید؛ ذخیره پیش‌نویس کافی نیست."]


def _hidden_documents(case):
    """مدرک مخصوص آقایان وقتی جنسیت «زن» ثبت شده نشان داده نمی‌شود؛ تا جنسیت ثبت نشده، اختیاری و قابل‌دیدن است."""
    from .models import Form001Draft, Gender

    draft = Form001Draft.objects.filter(case=case).only("gender").first()
    if draft is not None and draft.gender == Gender.FEMALE.value:
        return {MILITARY_CODE}
    return set()


def _guard(to_status):
    from dastyar.fulfilment.operations import passport_status_guard

    return passport_status_guard(to_status)


DEFINITION = ServiceDefinition(
    code=SERVICE_CODE,
    title="تمدید گذرنامه بزرگسال",
    workflow=WORKFLOW,
    protected_documents=PROTECTED_DOCUMENTS,
    suggested_documents=SUGGESTED_DOCUMENTS,
    profile_panel=_profile_panel,
    # تعرفه‌های قطعی (معماری ۹.۱ و چک‌لیست ۵۱). مبلغ واقعی هزینه دفتر دستی وارد می‌شود (بند ۵۰).
    hidden_documents=_hidden_documents,
    status_guards={
        "ready_mikhak": lambda case: _form_guard(case),
        "sent": lambda case: _guard("sent")(case),
        "closed": lambda case: _guard("closed")(case),
    },
    tariffs=(
        {"kind": "office_fee", "title": "هزینه دفتر گذرنامه", "amount": "100", "currency": "CAD", "optional": False},
        {"kind": "postage", "title": "پست", "amount": "65", "currency": "CAD", "optional": False},
        {"kind": "photo", "title": "خدمت عکس", "amount": "20", "currency": "CAD", "optional": True},
        {"kind": "money_order_fee", "title": "کارمزد خدمت مانی‌اوردر", "amount": "30", "currency": "CAD", "optional": True},
    ),
)
