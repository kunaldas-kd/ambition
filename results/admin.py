from django.contrib import admin

from .models import Alumni, PublishedResult


@admin.register(PublishedResult)
class PublishedResultAdmin(admin.ModelAdmin):
    list_display = ("student_name", "exam_name", "rank_or_score", "year", "is_verified", "consent_obtained", "is_published", "is_demo")
    list_filter = ("year", "is_verified", "consent_obtained", "is_published", "is_demo")


@admin.register(Alumni)
class AlumniAdmin(admin.ModelAdmin):
    list_display = ("student_name", "job_title", "organization", "exam_cleared", "passing_year", "phone_number", "is_verified", "is_published", "is_featured")
    list_filter = ("passing_year", "job_category", "is_verified", "consent_obtained", "is_published", "is_featured")
    search_fields = ("student_name", "phone_number", "email", "job_title", "organization", "exam_cleared")
