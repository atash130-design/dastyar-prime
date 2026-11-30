from django.contrib import admin

from .models import Case, CaseAssignment, StatusApproval


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ("number", "office", "service", "status", "is_open", "created_at")
    list_filter = ("office", "service", "is_open")
    readonly_fields = ("sequence", "number", "status", "is_open")


admin.site.register(CaseAssignment)
admin.site.register(StatusApproval)
