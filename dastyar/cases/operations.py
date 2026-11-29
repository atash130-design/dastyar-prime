"""
عملیات پرونده‌ها. همه بررسی‌های دسترسی در سمت سرور انجام می‌شود،
نه فقط با پنهان کردن دکمه‌ها.
"""

import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from dastyar.core.access import ASSIGNED_ONLY, FULL, Permission, log_action, require, scope_for
from dastyar.services.models import is_service_available

from .models import Case, CaseAssignment, CaseCounter, StatusApproval
from .signals import case_closed, case_opened


class DuplicateCaseOutOfScope(Exception):
    """پرونده باز وجود دارد اما خارج از دسترسی کاربر است؛ جزئیات افشا نمی‌شود."""

    message = "برای این شخص و این خدمت پرونده بازی وجود دارد. لطفاً با مسئول دفتر هماهنگ کنید."


def _surname_part(customer):
    """
    جواب CTO دور سوم: نام خانوادگی دقیقاً همان‌طور که نوشته شده، با فاصله‌های خودش.
    فارسی اگر هست؛ وگرنه لاتین همان‌طور که در گذرنامه چاپ شده.
    """
    surname = re.sub(r"\s+", " ", (customer.last_name_fa or "").strip())
    if not surname:
        surname = re.sub(r"\s+", " ", (customer.last_name_en or "").strip())
    if not surname:
        raise ValidationError("نام خانوادگی برای شماره پرونده لازم است.")
    return surname


def format_case_number(surname, sequence):
    # شمارنده چهار رقمی با صفر اول؛ پس از ۹۹۹۹ بدون بریدن ادامه می‌یابد (هرگز تکرار نمی‌شود).
    return f"{surname}-{sequence:04d}"


def _next_sequence(office):
    counter, _ = CaseCounter.objects.select_for_update().get_or_create(office=office)
    counter.last_number += 1
    counter.save(update_fields=["last_number"])
    return counter.last_number


def visible_cases(membership):
    """پرونده‌هایی که عضو اجازه دیدنشان را دارد؛ همیشه محدود به دفتر خودش."""
    scope = require(membership, Permission.VIEW_CASES)
    qs = Case.objects.filter(office=membership.office)
    if scope == ASSIGNED_ONLY:
        qs = qs.filter(assignments__membership=membership, assignments__ended_at__isnull=True)
    return qs.distinct()


def get_case(membership, case_id):
    try:
        return visible_cases(membership).get(pk=case_id)
    except Case.DoesNotExist:
        # پرونده دفتر دیگر یا پرونده محول‌نشده: هیچ تفاوتی در پاسخ نیست.
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")


def can_edit_case(membership, case):
    scope = scope_for(membership, Permission.EDIT_CASES)
    if scope == FULL:
        return case.office_id == membership.office_id
    if scope == ASSIGNED_ONLY:
        return case.assignments.filter(membership=membership, ended_at__isnull=True).exists()
    return False


def open_case(membership, customer, service):
    """
    تشکیل پرونده. اگر برای همان مشتری و همان خدمت پرونده باز باشد، همان برگردانده می‌شود.
    خروجی: (پرونده، آیا تازه ساخته شد)
    """
    if require(membership, Permission.EDIT_CASES) != FULL:
        # اینکه همکار بتواند پرونده تشکیل دهد هنوز تصمیم‌گیری نشده است.
        raise PermissionDenied("تشکیل پرونده برای نقش شما فعال نیست.")
    if customer.office_id != membership.office_id:
        raise PermissionDenied("مشتری متعلق به این دفتر نیست.")
    if not is_service_available(membership.office, service):
        raise PermissionDenied("این خدمت در این دفتر فعال نیست.")

    existing = Case.objects.filter(customer=customer, service=service, is_open=True).first()
    if existing:
        return _return_existing(membership, existing), False

    try:
        with transaction.atomic():
            sequence = _next_sequence(membership.office)
            case = Case.objects.create(
                office=membership.office,
                customer=customer,
                service=service,
                sequence=sequence,
                number=format_case_number(_surname_part(customer), sequence),
                status=service.definition.workflow.initial,
                created_by=membership.user,
            )
            log_action(membership, "case.created", case, number=case.number)
            # ماژول‌های دیگر (مثل مدارک) بدون وابستگی هسته پرونده به آن‌ها واکنش نشان می‌دهند.
            case_opened.send(sender=Case, case=case, membership=membership)
            return case, True
    except IntegrityError:
        # درخواست هم‌زمان یا دوبار کلیک: پرونده باز دیگری همین الان ساخته شده است.
        existing = Case.objects.get(customer=customer, service=service, is_open=True)
        return _return_existing(membership, existing), False


def _return_existing(membership, case):
    if not visible_cases(membership).filter(pk=case.pk).exists():
        raise DuplicateCaseOutOfScope()
    return case


def assign_case(membership, case, assignee_membership):
    if require(membership, Permission.EDIT_CASES) != FULL or case.office_id != membership.office_id:
        raise PermissionDenied("تخصیص پرونده برای نقش شما مجاز نیست.")
    if assignee_membership.office_id != case.office_id or not assignee_membership.is_active:
        raise PermissionDenied("عضو انتخاب‌شده عضو فعال این دفتر نیست.")
    with transaction.atomic():
        assignment, created = CaseAssignment.objects.get_or_create(
            case=case,
            membership=assignee_membership,
            ended_at=None,
            defaults={"assigned_by": membership.user},
        )
        if created:
            log_action(membership, "case.assigned", case, membership_id=assignee_membership.pk)
    return assignment


def unassign_case(membership, case, assignee_membership):
    if require(membership, Permission.EDIT_CASES) != FULL or case.office_id != membership.office_id:
        raise PermissionDenied("تغییر تخصیص برای نقش شما مجاز نیست.")
    updated = CaseAssignment.objects.filter(
        case=case, membership=assignee_membership, ended_at__isnull=True
    ).update(ended_at=timezone.now())
    if updated:
        log_action(membership, "case.unassigned", case, membership_id=assignee_membership.pk)


def approve_status_change(membership, case, to_status):
    """تغییر مرحله فقط با تأیید مسئول دفتر و فقط به وضعیت‌های مجاز گردش کار همان خدمت."""
    require(membership, Permission.APPROVE_STEPS)
    if case.office_id != membership.office_id:
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    workflow = case.workflow
    with transaction.atomic():
        case = Case.objects.select_for_update().get(pk=case.pk)
        if to_status not in workflow.allowed_next(case.status):
            raise ValidationError(f"انتقال از «{case.status_title}» به این وضعیت مجاز نیست.")
        guard = case.service.definition.status_guards.get(to_status)
        problems = guard(case) if guard else []
        if problems:
            raise ValidationError(problems)
        StatusApproval.objects.create(
            case=case, from_status=case.status, to_status=to_status, approved_by=membership.user
        )
        previous = case.status
        case.status = to_status
        case.is_open = to_status != workflow.closed
        case.save(update_fields=["status", "is_open"])
        log_action(membership, "case.status_changed", case, from_status=previous, to_status=to_status)
        if to_status == workflow.closed:
            # شکست بایگانی هرگز شرط بسته‌شدن را تغییر نمی‌دهد (بند ۹۳)؛ پس بعد از ثبت نهایی و با خطای جداگانه
            transaction.on_commit(lambda: case_closed.send(sender=Case, case=case, membership=membership))
    return case


def update_note(membership, case, note):
    if not can_edit_case(membership, case):
        raise PermissionDenied("پرونده یافت نشد یا دسترسی ندارید.")
    case.note = note
    case.save(update_fields=["note"])
    log_action(membership, "case.note_updated", case)
    return case
