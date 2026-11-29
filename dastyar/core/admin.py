from django.contrib import admin

from .models import ActionLog, LoginAttempt, Membership, Office, UserTheme


@admin.register(Office)
class OfficeAdmin(admin.ModelAdmin):
    list_display = ("title", "is_active", "created_at")


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "office", "role", "is_active")
    list_filter = ("role", "is_active", "office")


admin.site.register(UserTheme)


@admin.register(ActionLog)
class ActionLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "office", "user", "role", "action", "target_type")
    list_filter = ("office", "action")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username", "succeeded", "blocked", "ip_address")
    list_filter = ("succeeded", "blocked")
    search_fields = ("username",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
