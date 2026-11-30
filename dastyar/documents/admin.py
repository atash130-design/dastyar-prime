from django.contrib import admin

from .models import CaseDocument, DocumentAttachment, DocumentTemplate, StoredFile, TemplateItem


class TemplateItemInline(admin.TabularInline):
    model = TemplateItem
    extra = 0
    can_delete = False

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(DocumentTemplate)
class DocumentTemplateAdmin(admin.ModelAdmin):
    """نسخه‌های منتشرشده فقط‌خواندنی‌اند؛ انتشار نسخه جدید از عملیات مدارک انجام می‌شود."""

    list_display = ("office", "service", "version", "is_current", "published_at")
    inlines = [TemplateItemInline]

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


@admin.register(CaseDocument)
class CaseDocumentAdmin(admin.ModelAdmin):
    list_display = ("case", "item", "status")


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    list_display = ("short_id", "office", "customer", "content_type", "size", "uploaded_at")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(DocumentAttachment)
