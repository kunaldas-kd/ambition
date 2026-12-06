from django.contrib import admin

from .models import Material


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "category", "file_type", "is_public", "is_active", "download_count", "published_at")
    list_filter = ("is_public", "is_active", "file_type", "category", "course")
    search_fields = ("title", "description")
