"""عضویت فعال کاربر را روی درخواست قرار می‌دهد (فاز اول: هر کاربر فقط یک دفتر)."""

from .models import Membership


class MembershipMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.membership = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            request.membership = (
                Membership.objects.select_related("office")
                .filter(user=user, is_active=True, office__is_active=True)
                .first()
            )
        return self.get_response(request)
