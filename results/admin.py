from django.contrib import admin

from .models import PublishedResult


@admin.register(PublishedResult)
class PublishedResultAdmin(admin.ModelAdmin):
    list_display = ("student_name", "exam_name", "rank_or_score", "year", "is_verified", "consent_obtained", "is_published", "is_demo")
    list_filter = ("year", "is_verified", "consent_obtained", "is_published", "is_demo")
