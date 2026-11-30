from django.contrib import admin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("last_name_en", "first_name_en", "last_name_fa", "first_name_fa", "office")
    list_filter = ("office",)
