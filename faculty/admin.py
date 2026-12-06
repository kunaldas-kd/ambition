from django.contrib import admin

from .models import FacultyProfile


@admin.register(FacultyProfile)
class FacultyProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "subject", "qualification", "is_verified", "is_published", "is_demo")
    list_filter = ("is_verified", "is_published", "is_demo")
    search_fields = ("name", "subject", "qualification")
