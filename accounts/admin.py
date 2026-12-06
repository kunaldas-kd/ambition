from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "full_name", "role", "mobile_number", "is_active", "date_joined")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("email", "full_name", "mobile_number", "username")
    ordering = ("-date_joined",)
    fieldsets = BaseUserAdmin.fieldsets + (
        ("AMBITION Role & Profile", {"fields": ("full_name", "mobile_number", "role", "is_account_verified")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("AMBITION Role & Profile", {"fields": ("email", "full_name", "mobile_number", "role")}),
    )
