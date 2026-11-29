from django.conf import settings
from django.utils import timezone

from dastyar.core import jalali
from dastyar.core.access import Permission, scope_for
from dastyar.core.models import DEFAULT_THEME


def app_context(request):
    membership = getattr(request, "membership", None)
    theme = dict(DEFAULT_THEME)
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        personal = getattr(user, "theme", None) if hasattr(user, "theme") else None
        if personal is not None:
            theme = {"primary": personal.primary, "background": personal.background, "text": personal.text}
    today = timezone.localdate()
    return {
        "membership": membership,
        "theme": theme,
        "can_view_finance": bool(membership and scope_for(membership, Permission.VIEW_FINANCE)),
        "can_create_cases": bool(membership and membership.has_full_office_access),
        "today_shamsi": jalali.jalali_text(today),
        "today_gregorian": today.strftime("%Y-%m-%d"),
        "mikhak_url": settings.MIKHAK_URL,
    }
