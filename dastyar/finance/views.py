import datetime

from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from dastyar.core.access import Permission, scope_for
from dastyar.core.digits import to_latin, to_persian
from dastyar.web.views import _error_text, member_required

from . import operations as fin


def _back(case_id):
    return redirect(reverse("case_detail", args=[case_id]) + "?tab=costs#finance")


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


def _tariff_amount(case_service, kind):
    for t in case_service.definition.tariffs:
        if t["kind"] == kind:
            return t["amount"]
    return None


def costs_context(request, membership, case):
    """متن زبانه «هزینه‌ها». برای نقشی که مجوز مالی ندارد None برمی‌گردد."""
    if scope_for(membership, Permission.VIEW_FINANCE) is None:
        return None
    snap = fin.snapshot(membership, case.pk)
    snap["can_edit"] = scope_for(membership, Permission.EDIT_FINANCE) is not None and case.is_open
    snap["can_set_percent"] = scope_for(membership, Permission.SET_SHARE_PERCENT) is not None and case.is_open
    snap["last_percent"] = fin.last_office_percent(membership) if snap["can_set_percent"] else None
    snap["today"] = timezone.localdate().isoformat()
    return snap


@require_POST
@member_required
def entry_add(request, case_id):
    m = request.membership
    kind = request.POST.get("kind", "")
    amount = request.POST.get("amount", "")
    if request.POST.get("use_tariff"):
        from dastyar.cases.operations import get_case

        try:
            case = get_case(m, case_id)
        except PermissionDenied:
            raise Http404()
        amount = _tariff_amount(case.service, kind) or ""
    _run(request, fin.add_entry, m, case_id, kind, amount, request.POST.get("note", ""), success="قلم مالی ثبت شد.")
    return _back(case_id)


@require_POST
@member_required
def entry_amend(request, case_id, entry_id):
    _run(request, fin.amend_entry, request.membership, case_id, entry_id,
         request.POST.get("amount", ""), request.POST.get("reason", ""), success="مبلغ اصلاح شد؛ مبلغ قبلی در تاریخچه می‌ماند.")
    return _back(case_id)


@require_POST
@member_required
def entry_void(request, case_id, entry_id):
    _run(request, fin.void_entry, request.membership, case_id, entry_id, request.POST.get("reason", ""),
         success="ردیف باطل شد (حذف نمی‌شود و در تاریخچه می‌ماند).")
    return _back(case_id)


@require_POST
@member_required
def payment_add(request, case_id):
    p = request.POST
    _run(request, fin.add_payment, request.membership, case_id, p.get("amount", ""), p.get("currency", ""),
         p.get("method", ""), p.get("received_by", ""), p.get("paid_on") or None, p.get("note", ""),
         success="پرداخت مشتری ثبت شد.")
    return _back(case_id)


@require_POST
@member_required
def payment_void(request, case_id, payment_id):
    _run(request, fin.void_payment, request.membership, case_id, payment_id, request.POST.get("reason", ""),
         success="پرداخت باطل شد (حذف نمی‌شود).")
    return _back(case_id)


@require_POST
@member_required
def share_set(request, case_id):
    percent = request.POST.get("percent", "")
    if request.POST.get("use_last"):
        last = fin.last_office_percent(request.membership) if scope_for(request.membership, Permission.SET_SHARE_PERCENT) else None
        percent = "" if last is None else str(last)
    _run(request, fin.set_share_percent, request.membership, case_id, percent, success="درصد سهم ثبت شد.")
    return _back(case_id)


@require_POST
@member_required
def settle(request, case_id):
    settled = request.POST.get("settled") == "1"
    try:
        payment_id = int(request.POST.get("payment", ""))
    except ValueError:
        raise Http404()
    _run(request, fin.mark_settled, request.membership, case_id, payment_id, settled,
         success="تسویه علامت خورد." if settled else "علامت تسویه برداشته شد.")
    nxt = request.POST.get("next", "")
    if not nxt or not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}) or not nxt.startswith("/"):
        nxt = reverse("case_detail", args=[case_id]) + "?tab=costs#finance"
    return redirect(nxt)


@member_required
def daily(request):
    m = request.membership
    if scope_for(m, Permission.VIEW_FINANCE) is None:
        raise PermissionDenied("این صفحه برای نقش شما مجاز نیست.")
    raw = to_latin(request.GET.get("day", "")).strip()
    try:
        day = datetime.date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        day = timezone.localdate()
    return render(request, "finance/daily.html", {
        "page": "finance", "title": "تسویه روزانه", "day": day, "rows": fin.daily_rows(m, day),
        "can_edit": scope_for(m, Permission.EDIT_FINANCE) is not None,
    })
