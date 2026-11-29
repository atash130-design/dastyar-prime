"""
کنترل دسترسی مشترک: شناسه حساب + عضویت در دفتر + نقش + مجوز عملیات.

همه ماژول‌ها برای تصمیم دسترسی از همین‌جا استفاده می‌کنند تا منطق تکرار نشود.
"""

from django.core.exceptions import PermissionDenied

from .models import ActionLog, Membership, Role


class Permission:
    """مجوزهای عملیات. افزودن مجوز جدید نقش‌های فعلی را خودکار تغییر نمی‌دهد."""

    VIEW_CASES = "view_cases"
    EDIT_CASES = "edit_cases"
    VIEW_DOCUMENTS = "view_documents"
    APPROVE_DATA = "approve_data"
    APPROVE_STEPS = "approve_steps"
    SET_SHARE_PERCENT = "set_share_percent"
    # هزینه‌ها، پرداخت مشتری و تسویه: فقط مسئول دفتر و مدیر (معماری ۳.۱ و ۴.۳). همکار دسترسی مالی ندارد.
    VIEW_FINANCE = "view_finance"
    EDIT_FINANCE = "edit_finance"


# ماتریس فصل ۳.۱ معماری. «محول‌شده» با ASSIGNED_ONLY مشخص می‌شود.
FULL = "full"
ASSIGNED_ONLY = "assigned"

ROLE_PERMISSIONS = {
    Role.OFFICE_RESPONSIBLE: {
        Permission.VIEW_CASES: FULL,
        Permission.EDIT_CASES: FULL,
        Permission.VIEW_DOCUMENTS: FULL,
        Permission.APPROVE_DATA: FULL,
        Permission.APPROVE_STEPS: FULL,
        Permission.VIEW_FINANCE: FULL,
        Permission.EDIT_FINANCE: FULL,
    },
    Role.MANAGER: {
        Permission.VIEW_CASES: FULL,
        Permission.EDIT_CASES: FULL,
        Permission.VIEW_DOCUMENTS: FULL,
        Permission.SET_SHARE_PERCENT: FULL,
        Permission.VIEW_FINANCE: FULL,
        Permission.EDIT_FINANCE: FULL,
    },
    Role.COLLEAGUE: {
        Permission.VIEW_CASES: ASSIGNED_ONLY,
        Permission.EDIT_CASES: ASSIGNED_ONLY,
        Permission.VIEW_DOCUMENTS: ASSIGNED_ONLY,
    },
}


def get_membership(user, office):
    """عضویت فعال کاربر در دفتر؛ در غیر این صورت دسترسی رد می‌شود."""
    if user is None or not user.is_authenticated or not user.is_active:
        raise PermissionDenied("ورود لازم است.")
    try:
        return Membership.objects.select_related("office").get(
            user=user, office=office, is_active=True, office__is_active=True
        )
    except Membership.DoesNotExist:
        raise PermissionDenied("عضو این دفتر نیستید.")


def scope_for(membership, permission):
    """دامنه مجوز: FULL، ASSIGNED_ONLY یا None."""
    return ROLE_PERMISSIONS.get(membership.role, {}).get(permission)


def require(membership, permission):
    scope = scope_for(membership, permission)
    if scope is None:
        raise PermissionDenied("این عملیات برای نقش شما مجاز نیست.")
    return scope


def log_action(membership, action, target=None, **details):
    """ثبت یک اقدام در سابقه با حساب، نقش و زمان."""
    return ActionLog.objects.create(
        office=membership.office,
        user=membership.user,
        role=membership.role,
        action=action,
        target_type=type(target).__name__ if target is not None else "",
        target_id=str(target.pk) if target is not None else "",
        details=details,
    )
