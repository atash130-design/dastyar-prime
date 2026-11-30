from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from dastyar.cases.operations import can_edit_case, get_case
from dastyar.core.models import Membership
from dastyar.web.views import _content_disposition, _error_text, member_required

from . import operations as ops
from .models import DeficiencyLetter, LetterKind, MikhakRegistration, Shipment, ShipmentKind, Speed


def _back(case_id):
    return redirect(reverse("case_detail", args=[case_id]) + "?tab=summary#fulfilment")


def _run(request, func, *args, success=None, **kwargs):
    try:
        result = func(*args, **kwargs)
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, _error_text(exc))
        return None
    except ObjectDoesNotExist:
        raise Http404()
    if success:
        messages.success(request, success)
    return result


def panel_context(membership, case):
    return {
        "registration": MikhakRegistration.objects.filter(case=case).select_related("receipt").first(),
        "shipments": list(Shipment.objects.filter(case=case)),
        "letters": list(DeficiencyLetter.objects.filter(case=case)),
        "followups": list(case.follow_ups.select_related("assignee__user")),
        "warnings": ops.warnings(case),
        "can_edit": can_edit_case(membership, case) and case.is_open,
        "kinds": ShipmentKind, "speeds": Speed, "letter_kinds": LetterKind,
        "assignees": list(Membership.objects.filter(office=membership.office, is_active=True).order_by("role", "pk")),
        "today": timezone.localdate().isoformat(),
        "archive": __import__("dastyar.backup.models", fromlist=["x"]).ArchiveRecord.objects.filter(case=case).first(),
        "initial_done": any(s.kind == ShipmentKind.INITIAL and s.voided_at is None for s in Shipment.objects.filter(case=case)),
    }


@require_POST
@member_required
def receipt_save(request, case_id):
    _run(request, ops.save_receipt, request.membership, case_id, request.FILES.get("receipt"),
         request.POST.get("tracking_code", ""), request.POST.get("registered_on") or None,
         success="رسید و کد رهگیری ذخیره شد؛ ثبت میخک در سابقه آمد. مرحله پرونده تغییر نکرد.")
    return _back(case_id)


@require_POST
@member_required
def shipment_add(request, case_id):
    p = request.POST
    _run(request, ops.record_shipment, request.membership, case_id, p.get("kind", ""), p.get("tracking_number", ""),
         p.get("shipped_on") or None, p.get("speed", ""), p.get("note", ""), success="ارسال ثبت شد.")
    return _back(case_id)


@require_POST
@member_required
def shipment_void(request, case_id, shipment_id):
    _run(request, ops.void_shipment, request.membership, case_id, shipment_id, request.POST.get("reason", ""),
         success="ارسال باطل شد.")
    return _back(case_id)


@require_POST
@member_required
def letter_add(request, case_id):
    p = request.POST
    _run(request, ops.add_letter, request.membership, case_id, p.get("kind", ""), p.get("received_on") or None,
         p.get("note", ""), request.FILES.get("file"), success="نامه رفع نقص ذخیره شد و پیگیری همان روز ساخته شد.")
    return _back(case_id)


@require_POST
@member_required
def followup_add(request, case_id):
    p = request.POST
    _run(request, ops.add_followup, request.membership, case_id, p.get("title", ""), p.get("due", ""),
         p.get("assignee") or None, success="پیگیری ثبت شد.")
    return _back(case_id)


@require_POST
@member_required
def followup_done(request, case_id, followup_id):
    done = request.POST.get("done") == "1"
    _run(request, ops.set_followup_done, request.membership, case_id, followup_id, done,
         success="انجام شد." if done else "دوباره باز شد.")
    nxt = request.POST.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return _back(case_id)


def _serve(stored, name):
    with stored.working_file.open("rb") as fh:
        data = fh.read()
    response = HttpResponse(data, content_type=stored.working_content_type)
    response["Content-Disposition"] = _content_disposition("inline", name)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@member_required
def receipt_file(request, case_id):
    try:
        case = get_case(request.membership, case_id)
    except PermissionDenied:
        raise Http404()
    reg = MikhakRegistration.objects.filter(case=case).select_related("receipt").first()
    if reg is None:
        raise Http404()
    return _serve(reg.receipt, f"{case.number} - رسید میخک{reg.receipt.working_extension}")


@member_required
def letter_file(request, case_id, letter_id):
    try:
        case = get_case(request.membership, case_id)
    except PermissionDenied:
        raise Http404()
    letter = DeficiencyLetter.objects.filter(pk=letter_id, case=case, file__isnull=False).select_related("file").first()
    if letter is None:
        raise Http404()
    return _serve(letter.file, f"{case.number} - نامه رفع نقص{letter.file.working_extension}")


@member_required
def followups(request):
    m = request.membership
    today = timezone.localdate()
    show_done = request.GET.get("done") == "1"
    rows = list(ops.followups_for(m, include_done=show_done).order_by("due_date", "pk"))
    return render(request, "fulfilment/followups.html", {
        "page": "followups", "title": "پیگیری‌ها", "rows": rows, "today": today, "show_done": show_done,
    })


# ---------- چاپ: رسید پرداخت، چک‌لیست مدارک، برگه ارسال، لیبل UPS، مدارک انتخاب‌شده (بند ۲۲) ----------

PRINT_KINDS = {"receipt": "رسید پرداخت", "checklist": "چک‌لیست مدارک", "shipping": "برگه ارسال", "label": "لیبل UPS", "documents": "چاپ مدارک"}


@member_required
def print_page(request, case_id, kind):
    from dastyar.core.access import Permission, scope_for
    from dastyar.documents import operations as docs
    from dastyar.documents.models import DocumentAttachment
    from dastyar.finance import calc
    from dastyar.passport_renewal.models import Form001Draft

    if kind not in PRINT_KINDS:
        raise Http404()
    m = request.membership
    try:
        case = get_case(m, case_id)
    except PermissionDenied:
        raise Http404()
    ctx = {"kind": kind, "kind_title": PRINT_KINDS[kind], "case": case, "office": m.office, "page": "case",
           "title": f"{PRINT_KINDS[kind]} — {case.number}", "today": timezone.localdate()}
    if kind == "receipt":
        if scope_for(m, Permission.VIEW_FINANCE) is None:
            raise PermissionDenied("رسید پرداخت برای نقش شما مجاز نیست.")
        entries, payments = list(case.finance_entries.all()), list(case.customer_payments.all())
        ctx.update(entries=[e for e in entries if e.is_active], payments=[p for p in payments if p.is_active],
                   totals=calc.totals(entries), paid=calc.paid_totals(payments), balances=calc.balances(entries, payments))
    elif kind == "checklist":
        ctx["documents"] = list(docs.case_documents(m, case))
    elif kind == "shipping":
        ctx.update(shipments=list(Shipment.objects.filter(case=case, voided_at__isnull=True)),
                   registration=MikhakRegistration.objects.filter(case=case).first(),
                   contents=["کپی مدارک", "اصل گذرنامه منقضی‌شده", "دو قطعه عکس", "مانی‌اوردر", "فرم ۰۰۱", "لیبل UPS"])
    elif kind == "label":
        draft = Form001Draft.objects.filter(case=case).first()
        which = request.GET.get("to", "washington")
        customer_address = ""
        if draft and any([draft.address, draft.city, draft.postal]):
            unit = f", UNIT {draft.unit}" if draft.unit else ""
            customer_address = f"{draft.address}{unit}\n{draft.city} {draft.province} {draft.postal}".strip()
        ctx.update(which=which, to_address=customer_address if which == "customer" else m.office.ship_to_address,
                   from_address=m.office.ship_from_address)
    elif kind == "documents":
        try:
            ids = [int(i) for i in request.GET.getlist("attachment")]
        except ValueError:
            raise Http404()
        docs.case_documents(m, case)
        ctx["attachments"] = list(DocumentAttachment.objects.select_related("case_document__item", "stored_file")
                                  .filter(case_document__case=case, pk__in=ids, set_aside_at__isnull=True).order_by("pk"))
    from dastyar.core.access import log_action

    log_action(m, "print.opened", case, kind=kind)
    return render(request, "fulfilment/print.html", ctx)
