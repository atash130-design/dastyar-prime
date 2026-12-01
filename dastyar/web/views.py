"""
صفحات رابط کاربری. هر صفحه فقط عملیات ماژول‌های هسته را صدا می‌زند؛
منطق دسترسی و قواعد کاری اینجا تکرار نمی‌شود.
"""

import functools
import re
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, F, Func, OuterRef, Q, Value
from django.db.models.functions import Concat
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from dastyar.cases import operations as cases
from dastyar.cases.models import Case
from dastyar.core.access import FULL, Permission, scope_for
from dastyar.core.digits import to_latin, to_persian
from dastyar.core.models import ActionLog, Membership, Role, UserTheme
from dastyar.customers import operations as customers
from dastyar.customers.models import Customer
from dastyar.documents import operations as docs
from dastyar.documents import preview
from dastyar.documents.models import CaseDocument, DocumentAttachment, DocumentStatus, StoredFile
from dastyar.services.models import OfficeService, Service

from .forms import CustomerForm, NewCaseForm, ThemeForm, UploadForm

TABS = (
    ("summary", "خلاصه و پیگیری"),
    ("documents", "مدارک"),
    ("profile", "مشخصات و فرم ۰۰۱"),
    ("costs", "هزینه‌ها"),
    ("history", "سابقه اقدامات"),
)

ACTION_TITLES = {
    "case.created": "تشکیل پرونده",
    "case.assigned": "تخصیص پرونده",
    "case.unassigned": "پایان تخصیص",
    "case.status_changed": "تغییر مرحله با تأیید",
    "case.note_updated": "ویرایش یادداشت",
    "customer.updated": "اصلاح مشخصات مشتری",
    "finance.entry_added": "ثبت قلم مالی",
    "finance.entry_amended": "اصلاح مبلغ",
    "finance.entry_voided": "باطل کردن قلم مالی",
    "finance.payment_added": "ثبت پرداخت مشتری",
    "finance.payment_voided": "باطل کردن پرداخت",
    "finance.share_set": "ثبت درصد سهم",
    "finance.settled": "علامت تسویه",
    "finance.settlement_unmarked": "برداشتن علامت تسویه",
    "documents.uploaded": "افزودن مدرک",
    "documents.reused": "استفاده مجدد از مدرک",
    "documents.set_aside": "کنار گذاشتن مدرک",
    "documents.jpg_exported": "خروجی JPG برای میخک",
    "print.opened": "باز کردن صفحه چاپ",
    "form001.printed": "چاپ فرم ۰۰۱",
    "archive.built": "بایگانی پرونده",
    "archive.failed": "شکست بایگانی پرونده",
    "archive.retried": "تلاش دوباره بایگانی",
    "backup.office_export": "پشتیبان کامل دفتر",
    "backup.case_export": "دانلود نسخه پرونده",
    "office.addresses_updated": "تغییر نشانی‌های برگه ارسال",
    "fulfilment.followup_reopened": "بازکردن دوباره پیگیری",
    "fulfilment.followup_done": "انجام پیگیری",
    "fulfilment.followup_added": "ثبت پیگیری",
    "fulfilment.letter_saved": "ذخیره نامه رفع نقص",
    "fulfilment.shipment_voided": "باطل کردن ارسال",
    "fulfilment.shipment_recorded": "ثبت ارسال",
    "fulfilment.receipt_updated": "اصلاح رسید یا کد رهگیری",
    "fulfilment.receipt_saved": "ثبت میخک و ذخیره رسید",
    "documents.restored": "بازگرداندن مدرک",
    "documents.page_approved": "تأیید صفحه",
    "documents.status_changed": "تغییر وضعیت مدرک",
    "documents.focus_region_set": "تنظیم ناحیه بلوک اطلاعات تصویر",
    "documents.focus_region_cleared": "بازنشانی ناحیه بلوک اطلاعات تصویر",
    "form001.draft_saved": "ذخیره پیش‌نویس فرم ۰۰۱",
    "form001.suggestions_accepted": "تأیید پیشنهادهای فرم ۰۰۱",
    "form001.reading_accepted": "اعمال مقدار خواندن گذرنامه",
    "documents.mrz_read": "خواندن محلی MRZ گذرنامه",
    "form001.suggestion_dismissed": "رد پیشنهاد فرم ۰۰۱",
    "form001.value_confirmed": "تأیید مقدار پیشنهادی فرم ۰۰۱",
    "form001.blank_confirmed": "تأیید خالی‌ماندن فیلد فرم ۰۰۱",
    "form001.blank_unconfirmed": "لغو تأیید خالی‌ماندن فیلد",
    "form001.residence_image_set": "انتخاب تصویر مدرک اقامت فرم ۰۰۱",
    "form001.version_saved": "تأیید و ذخیره نسخه فرم ۰۰۱",
}


def member_required(view):
    @login_required
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.membership is None:
            raise PermissionDenied("حساب شما عضو فعال هیچ دفتری نیست.")
        return view(request, *args, **kwargs)

    return wrapper


def _enabled_services(office):
    return Service.objects.filter(
        is_active=True, office_services__office=office, office_services__is_enabled=True
    )


def _incomplete_subquery():
    return Exists(
        CaseDocument.objects.filter(
            case=OuterRef("pk"),
            item__is_required=True,
            status__in=[DocumentStatus.NOT_RECEIVED, DocumentStatus.NEEDS_REPLACEMENT],
        )
    )


_SPACES = re.compile(r"[\s\u200c]+")


def _no_spaces(expr):
    return Func(expr, Value(r"[[:space:]\u200c]+"), Value(""), Value("g"), function="regexp_replace")


def _digits_only(field):
    # تلفن با هر قالبی (خط تیره، پرانتز، فاصله) فقط با ارقامش مقایسه می‌شود.
    return Func(F(field), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")


def _error_text(exc):
    if isinstance(exc, ValidationError):
        return " ".join(exc.messages)
    return str(exc) or "این عملیات مجاز نیست."


# ---------- میز کار امروز ----------


@member_required
def today(request):
    m = request.membership
    visible = cases.visible_cases(m).select_related("customer", "service")
    open_cases = visible.filter(is_open=True)
    incomplete = open_cases.annotate(incomplete=_incomplete_subquery()).filter(incomplete=True)
    stats = [
        {"label": "پرونده‌های باز", "value": open_cases.count(), "hint": "همه پرونده‌های در جریان", "tone": "main"},
        {"label": "مدارک ناقص", "value": incomplete.count(), "hint": "پرونده‌های دارای مدرک اجباری دریافت‌نشده", "tone": "amber"},
        {"label": "آماده ثبت میخک", "value": open_cases.filter(status="ready_mikhak").count(), "hint": "پس از پرداخت و چاپ فرم", "tone": "violet"},
    ]
    return render(request, "web/today.html", {
        "page": "today",
        "title": "میز کار امروز",
        "stats": stats,
        "services": _enabled_services(m.office),
        "today_date": timezone.localdate(),
        "due_followups": __import__("dastyar.fulfilment.operations", fromlist=["x"]).followups_for(m).filter(
            due_date__lte=timezone.localdate()).order_by("due_date")[:8],
        "incomplete_cases": incomplete.order_by("-created_at")[:6],
        "recent_cases": visible.order_by("-created_at")[:8],
    })


# ---------- فهرست و جست‌وجو ----------


@member_required
def case_list(request, search_mode=False):
    m = request.membership
    qs = cases.visible_cases(m).select_related("customer", "service")
    q_typed = request.GET.get("q", "").strip()
    # قانون اعداد: ارقام فارسی و عربی هنگام جست‌وجو به لاتین (مثل ذخیره‌سازی) تبدیل می‌شوند.
    q = to_latin(q_typed)
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        # جواب CTO دور سوم: فاصله‌ها (و نیم‌فاصله) در جست‌وجو نادیده گرفته می‌شوند.
        compact = _SPACES.sub("", q)
        qs = qs.annotate(
            number_c=_no_spaces(F("number")),
            name_fa_c=_no_spaces(Concat("customer__first_name_fa", "customer__last_name_fa")),
            name_en_c=_no_spaces(Concat("customer__first_name_en", "customer__last_name_en")),
            last_fa_c=_no_spaces(F("customer__last_name_fa")),
            last_en_c=_no_spaces(F("customer__last_name_en")),
        )
        cond = (
            Q(number_c__icontains=compact) | Q(tracking_code__icontains=q)
            | Q(name_fa_c__icontains=compact) | Q(name_en_c__icontains=compact)
            | Q(last_fa_c__icontains=compact) | Q(last_en_c__icontains=compact)
        )
        if len(digits) >= 3:
            qs = qs.annotate(
                mobile_digits=_digits_only("customer__phone_mobile"),
                home_digits=_digits_only("customer__phone_home"),
            )
            cond |= Q(mobile_digits__contains=digits) | Q(home_digits__contains=digits)
        qs = qs.filter(cond)
    filters = {
        "service": request.GET.get("service", ""),
        "status": request.GET.get("status", ""),
        "year": to_latin(request.GET.get("year", "")),
        "assignee": request.GET.get("assignee", ""),
        "incomplete": request.GET.get("incomplete", ""),
        "open": request.GET.get("open", "" if search_mode else "1"),
    }
    if filters["service"]:
        qs = qs.filter(service__code=filters["service"])
    if filters["status"]:
        qs = qs.filter(status=filters["status"])
    if filters["year"].isdigit():
        qs = qs.filter(created_at__year=int(filters["year"]))
    if filters["assignee"].isdigit():
        qs = qs.filter(assignments__membership_id=int(filters["assignee"]), assignments__ended_at__isnull=True)
    if filters["incomplete"]:
        qs = qs.annotate(incomplete=_incomplete_subquery()).filter(incomplete=True)
    if filters["open"] == "1":
        qs = qs.filter(is_open=True)
    sort = request.GET.get("sort", "recent")
    qs = qs.order_by("customer__last_name_fa", "customer__first_name_fa") if sort == "name" else qs.order_by("-created_at")

    services = _enabled_services(m.office)
    statuses = []
    for s in services:
        for st in s.definition.workflow.statuses:
            if (st.code, st.title) not in statuses:
                statuses.append((st.code, st.title))
    assignees = (
        Membership.objects.filter(office=m.office, is_active=True).select_related("user")
        if m.has_full_office_access else []
    )
    return render(request, "web/case_list.html", {
        "page": "search" if search_mode else "cases",
        "title": "جست‌وجوی پرونده‌ها" if search_mode else "پرونده‌ها",
        "search_mode": search_mode,
        "cases": qs.distinct()[:200],
        "q": q_typed,
        "filters": filters,
        "sort": sort,
        "services": services,
        "statuses": statuses,
        "assignees": assignees,
    })


@member_required
def case_search(request):
    return case_list(request, search_mode=True)


# ---------- تشکیل پرونده ----------


@member_required
def case_new(request):
    m = request.membership
    if not m.has_full_office_access:
        raise PermissionDenied("تشکیل پرونده برای نقش شما فعال نیست.")
    services = _enabled_services(m.office)
    form = NewCaseForm(request.POST or None, services=services, initial={"service": request.GET.get("service")})
    duplicates = None
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        choice = data.get("customer_choice") or ""
        if not choice:
            kind, found = customers.find_possible_duplicates(
                m, national_id=data["national_id"], phone=data["phone_mobile"], last_name=data["last_name_en"]
            )
            if found:
                duplicates = {"kind": kind, "customers": found}
        if duplicates is None:
            try:
                with transaction.atomic():
                    if choice and choice != "new":
                        customer = get_object_or_404(Customer, pk=choice, office=m.office)
                    else:
                        customer = Customer(
                            office=m.office,
                            first_name_fa=data["first_name_fa"].strip(),
                            last_name_fa=data["last_name_fa"].strip(),
                            first_name_en=data["first_name_en"],
                            last_name_en=data["last_name_en"],
                            # فرم تشکیل پرونده «مطابق گذرنامه» است؛ منبع ثبت می‌شود (cto-answers-9)
                            latin_name_source=Customer.LATIN_FROM_PASSPORT_ENTRY,
                            national_id=data["national_id"],
                            phone_mobile=data["phone_mobile"],
                        )
                        customer.full_clean()
                        customer.save()
                    case, created = cases.open_case(m, customer, data["service"])
            except cases.DuplicateCaseOutOfScope as exc:
                messages.error(request, exc.message)
            except (ValidationError, PermissionDenied) as exc:
                messages.error(request, _error_text(exc))
            else:
                if created:
                    messages.success(request, f"پرونده {to_persian(case.number)} تشکیل شد.")
                else:
                    messages.warning(request, "برای این مشتری و این خدمت پرونده باز وجود دارد؛ همان پرونده باز شد.")
                return redirect(reverse("case_detail", args=[case.pk]) + "?tab=documents")
    return render(request, "web/case_new.html", {
        "page": "new", "title": "تشکیل پرونده جدید", "form": form, "duplicates": duplicates,
    })


# ---------- صفحه پرونده ----------


def _case_or_404(m, case_id):
    try:
        return cases.get_case(m, case_id)
    except PermissionDenied:
        raise Http404("پرونده یافت نشد.")


@member_required
def case_detail(request, case_id):
    m = request.membership
    case = _case_or_404(m, case_id)
    tab = request.GET.get("tab", "summary")
    if tab not in dict(TABS):
        tab = "summary"
    workflow = case.workflow
    codes = workflow.codes()
    current_index = codes.index(case.status)
    steps = [
        {"title": s.title, "done": i < current_index, "current": i == current_index}
        for i, s in enumerate(workflow.statuses)
    ]
    next_steps = [(code, workflow.title_of(code)) for code in workflow.allowed_next(case.status)]
    ctx = {
        "page": "case",
        "title": to_persian(case.number),
        "case": case,
        "tab": tab,
        "tabs": TABS,
        "steps": steps,
        "next_steps": next_steps,
        "can_approve_steps": scope_for(m, Permission.APPROVE_STEPS) is not None,
        "can_approve_documents": scope_for(m, Permission.APPROVE_DATA) is not None,
        "can_edit": cases.can_edit_case(m, case),
        "can_assign": scope_for(m, Permission.EDIT_CASES) == FULL,
        "completion": docs.completion(case),
        "assignments": case.assignments.filter(ended_at__isnull=True).select_related("membership__user"),
    }
    if ctx["can_assign"]:
        assigned_ids = {a.membership_id for a in ctx["assignments"]}
        ctx["colleagues"] = Membership.objects.filter(
            office=m.office, is_active=True, role=Role.COLLEAGUE
        ).exclude(pk__in=assigned_ids).select_related("user")
    if tab == "summary":
        from dastyar.fulfilment.views import panel_context

        ctx["ful"] = panel_context(m, case)
    if tab == "documents":
        documents = list(docs.case_documents(m, case))
        for d in documents:
            d.active_attachments = [a for a in d.attachments.all() if a.is_active]
            d.set_aside_attachments = [a for a in d.attachments.all() if not a.is_active]
        ctx["documents"] = documents
        ctx["upload_form"] = UploadForm()
        ctx["statuses"] = DocumentStatus.choices
        ctx["missing_text"] = docs.missing_documents_text(m, case)
        if ctx["can_edit"]:
            used = {a.stored_file_id for d in documents for a in d.attachments.all()}
            ctx["reusable"] = [f for f in docs.reusable_files(m, case) if f.pk not in used]
    elif tab == "profile":
        c = case.customer
        # ذخیره لاتین، نمایش فارسی: ارقام در فیلدهای فرم مشخصات فارسی نشان داده می‌شوند.
        ctx["customer_form"] = CustomerForm(
            initial={
                # کد ملی فارسی؛ تلفن لاتین (شماره تماسی)
                f: (to_persian(getattr(c, f)) if f == "national_id" else getattr(c, f))
                for f in customers.EDITABLE_FIELDS
            }
        )
        panel = case.service.definition.profile_panel
        if panel is not None:
            ctx["service_panel_template"], panel_ctx = panel(request, m, case)
            ctx.update(panel_ctx)
    elif tab == "costs":
        from dastyar.finance.views import costs_context

        ctx["fin"] = costs_context(request, m, case)
    elif tab == "history":
        logs = ActionLog.objects.filter(
            office=m.office, target_type="Case", target_id=str(case.pk)
        ).select_related("user")
        for log in logs:
            log.title = ACTION_TITLES.get(log.action, log.action)
        ctx["logs"] = logs
    return render(request, "web/case_detail.html", ctx)


def _back(case, tab):
    return redirect(reverse("case_detail", args=[case.pk]) + f"?tab={tab}")


def _run(request, func, *args, success=None):
    try:
        result = func(*args)
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, _error_text(exc))
        return None
    if success:
        messages.success(request, success)
    return result if result is not None else True


@require_POST
@member_required
def case_status(request, case_id):
    m = request.membership
    case = _case_or_404(m, case_id)
    to_status = request.POST.get("to_status", "")
    _run(request, cases.approve_status_change, m, case, to_status, success="مرحله با تأیید شما تغییر کرد.")
    return _back(case, "summary")


@require_POST
@member_required
def case_note(request, case_id):
    m = request.membership
    case = _case_or_404(m, case_id)
    _run(request, cases.update_note, m, case, request.POST.get("note", ""), success="یادداشت ذخیره شد.")
    return _back(case, "summary")


@require_POST
@member_required
def case_assign(request, case_id):
    m = request.membership
    case = _case_or_404(m, case_id)
    target = get_object_or_404(Membership, pk=request.POST.get("membership"), office=m.office)
    if request.POST.get("action") == "remove":
        _run(request, cases.unassign_case, m, case, target, success="تخصیص برداشته شد.")
    else:
        _run(request, cases.assign_case, m, case, target, success="پرونده محول شد.")
    return _back(case, "summary")


@require_POST
@member_required
def customer_update(request, case_id):
    m = request.membership
    case = _case_or_404(m, case_id)
    form = CustomerForm(request.POST)
    if not form.is_valid():
        for errors in form.errors.values():
            messages.error(request, " ".join(errors))
        return _back(case, "profile")
    _run(request, customers.update_customer, m, case, form.cleaned_data, success="مشخصات ذخیره شد.")
    return _back(case, "profile")


# ---------- مدارک ----------


def _case_document(m, case_id, doc_id):
    case = _case_or_404(m, case_id)
    return case, get_object_or_404(CaseDocument, pk=doc_id, case=case)


def _attachment(m, case_id, attachment_id):
    case = _case_or_404(m, case_id)
    attachment = get_object_or_404(
        DocumentAttachment.objects.select_related("case_document", "stored_file"),
        pk=attachment_id, case_document__case=case,
    )
    return case, attachment


@require_POST
@member_required
def document_upload(request, case_id, doc_id):
    m = request.membership
    case, case_document = _case_document(m, case_id, doc_id)
    form = UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "فایلی انتخاب نشده است.")
    else:
        _run(request, docs.upload_document, m, case_document, form.cleaned_data["file"], success="مدرک افزوده شد.")
    return _back(case, "documents")


@require_POST
@member_required
def document_reuse(request, case_id, doc_id):
    m = request.membership
    case, case_document = _case_document(m, case_id, doc_id)
    stored = get_object_or_404(StoredFile, pk=request.POST.get("file"), office=m.office)
    _run(request, docs.reuse_file, m, case_document, stored, success="مدرک موجود به این پرونده وصل شد.")
    return _back(case, "documents")


@require_POST
@member_required
def document_status(request, case_id, doc_id):
    m = request.membership
    case, case_document = _case_document(m, case_id, doc_id)
    status = request.POST.get("status", "")
    if status not in DocumentStatus.values:
        messages.error(request, "وضعیت نامعتبر است.")
    else:
        _run(request, docs.change_status, m, case_document, status, success="وضعیت مدرک تغییر کرد.")
    return _back(case, "documents")


@require_POST
@member_required
def attachment_action(request, case_id, attachment_id):
    m = request.membership
    case, attachment = _attachment(m, case_id, attachment_id)
    action = request.POST.get("action")
    if action == "set_aside":
        _run(request, docs.set_aside, m, attachment, success="مدرک کنار گذاشته شد و قابل بازگرداندن است.")
    elif action == "restore":
        _run(request, docs.restore, m, attachment, success="مدرک بازگردانده شد.")
    elif action == "approve_page":
        _run(request, docs.approve_page, m, attachment, success="صفحه تأیید شد.")
    return _back(case, "documents")


def _content_disposition(kind, filename):
    ascii_fallback = "document" + (filename[filename.rfind("."):] if "." in filename else "")
    return f"{kind}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"


@member_required
def attachment_file(request, case_id, attachment_id):
    """نمایش یا دانلود فایل فقط پس از بررسی دسترسی به پرونده."""
    m = request.membership
    case, attachment = _attachment(m, case_id, attachment_id)
    docs.case_documents(m, case)  # بررسی مجوز مشاهده مدارک
    stored = attachment.stored_file
    with stored.working_file.open("rb") as fh:
        data = fh.read()
    response = HttpResponse(data, content_type=stored.working_content_type)
    kind = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = _content_disposition(kind, attachment.display_name)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@member_required
def export_jpg(request, case_id):
    """خروجی JPG (کمتر از ۳۰۰ کیلوبایت برای هر صفحه) از مدارک انتخاب‌شده؛ یک JPG یا ZIP از چند JPG."""
    import io
    import zipfile

    from dastyar.documents import export

    m = request.membership
    case = _case_or_404(m, case_id)
    docs.case_documents(m, case)  # بررسی مجوز مشاهده مدارک
    ids = request.POST.getlist("attachment") or request.GET.getlist("attachment")
    try:
        ids = [int(i) for i in ids]
    except ValueError:
        raise Http404()
    attachments = list(DocumentAttachment.objects.select_related("case_document__item", "stored_file")
                       .filter(case_document__case=case, pk__in=ids, set_aside_at__isnull=True).order_by("pk"))
    if not attachments:
        messages.error(request, "مدرکی برای خروجی انتخاب نشده است.")
        return _back(case, "documents")
    files = []
    try:
        for a in attachments:
            pages = export.pages_as_jpeg(a.stored_file)
            for number, data in pages:
                files.append((export.jpg_name(a.display_name, number, len(pages)), data))
    except ValidationError as exc:
        messages.error(request, _error_text(exc))
        return _back(case, "documents")
    log = __import__("dastyar.core.access", fromlist=["log_action"]).log_action
    log(m, "documents.jpg_exported", case, files=len(files))
    if len(files) == 1:
        name, data = files[0]
        response = HttpResponse(data, content_type="image/jpeg")
        response["Content-Disposition"] = _content_disposition("attachment", name)
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:  # JPG از قبل فشرده است
            for name, data in files:
                zf.writestr(name, data)
        response = HttpResponse(buf.getvalue(), content_type="application/zip")
        response["Content-Disposition"] = _content_disposition("attachment", f"{case.number} - JPG.zip")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@member_required
def attachment_page(request, case_id, attachment_id, page):
    """تصویر یک صفحه PDF برای پیش‌نمایش داخل اپ."""
    m = request.membership
    case, attachment = _attachment(m, case_id, attachment_id)
    docs.case_documents(m, case)
    if not attachment.stored_file.is_pdf:
        raise Http404()
    try:
        png = preview.render_pdf_page_png(attachment.stored_file, page - 1)
    except ValidationError:
        raise Http404()
    response = HttpResponse(png, content_type="image/png")
    response["Cache-Control"] = "private, no-store"
    return response


@member_required
def attachment_preview(request, case_id, attachment_id):
    m = request.membership
    case, attachment = _attachment(m, case_id, attachment_id)
    docs.case_documents(m, case)
    stored = attachment.stored_file
    pages, error = [], None
    if stored.is_pdf:
        try:
            pages = range(1, preview.page_count(stored) + 1)
        except ValidationError as exc:
            error = _error_text(exc)
    return render(request, "web/preview.html", {
        "page": "case", "title": attachment.display_name, "case": case,
        "attachment": attachment, "pages": pages, "error": error,
    })


# ---------- تنظیمات و راهنما ----------


@member_required
def settings_view(request):
    theme, _ = UserTheme.objects.get_or_create(user=request.user)
    m = request.membership
    can_office = bool(m and m.role != Role.COLLEAGUE)
    if request.method == "POST" and request.POST.get("action") == "office_addresses":
        if not can_office:
            raise PermissionDenied("این تنظیم برای نقش شما مجاز نیست.")
        m.office.ship_from_address = request.POST.get("ship_from_address", "").strip()[:500]
        m.office.ship_to_address = request.POST.get("ship_to_address", "").strip()[:500]
        m.office.save(update_fields=["ship_from_address", "ship_to_address"])
        from dastyar.core.access import log_action

        log_action(m, "office.addresses_updated", m.office)
        messages.success(request, "نشانی‌های برگه ارسال ذخیره شد.")
        return redirect("settings")
    if request.method == "POST":
        if request.POST.get("action") == "reset":
            theme.reset()
            theme.save()
            messages.success(request, "رنگ‌ها به پیش‌فرض برگشت.")
            return redirect("settings")
        form = ThemeForm(request.POST, instance=theme)
        if form.is_valid():
            form.save()
            messages.success(request, "تم شخصی ذخیره شد. این تغییر فقط روی ظاهر حساب شما اثر دارد.")
            return redirect("settings")
    else:
        form = ThemeForm(instance=theme)
    return render(request, "web/settings.html", {"page": "settings", "title": "تنظیمات شخصی", "form": form,
                                                  "can_office": can_office, "office": m.office if m else None})


@member_required
def help_view(request):
    return render(request, "web/help.html", {"page": "help", "title": "راهنما و پشتیبان"})
