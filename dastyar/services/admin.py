from django.contrib import admin

from .models import OfficeService, Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "is_active")


@admin.register(OfficeService)
class OfficeServiceAdmin(admin.ModelAdmin):
    list_display = ("office", "service", "is_enabled")
