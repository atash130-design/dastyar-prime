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
