from django.contrib import admin

from .models import CurrentAffairsArticle, Notice


@admin.register(Notice)
class NoticeAdmin(admin.ModelAdmin):
    list_display = ("title", "exam_name", "issuing_authority", "notice_date", "deadline", "status", "is_published", "is_verified")
    list_filter = ("status", "is_published", "is_verified", "category")
    search_fields = ("title", "exam_name", "issuing_authority")


@admin.register(CurrentAffairsArticle)
class CurrentAffairsArticleAdmin(admin.ModelAdmin):
    list_display = ("title", "update_type", "subject_category", "published_date", "is_published", "is_demo")
    list_filter = ("update_type", "is_published", "is_demo")
    prepopulated_fields = {"slug": ("title",)}
