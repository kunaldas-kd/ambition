from django.contrib import admin

from .models import Category, Course, Subject, SyllabusChapter, SyllabusTopic, SyllabusVersion


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "short_code", "display_order", "is_active")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "learning_mode", "duration", "is_published", "is_featured", "is_active")
    list_filter = ("category", "learning_mode", "is_published", "is_featured", "is_active")
    search_fields = ("title", "short_summary", "description")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("name", "course", "code", "display_order")
    list_filter = ("course",)


@admin.register(SyllabusVersion)
class SyllabusVersionAdmin(admin.ModelAdmin):
    list_display = ("course", "version_label", "title", "status", "published_at", "updated_at")
    list_filter = ("status", "course")


@admin.register(SyllabusChapter)
class SyllabusChapterAdmin(admin.ModelAdmin):
    list_display = ("syllabus_version", "subject", "chapter_number", "title")
    list_filter = ("syllabus_version", "subject")


@admin.register(SyllabusTopic)
class SyllabusTopicAdmin(admin.ModelAdmin):
    list_display = ("title", "chapter", "estimated_hours", "display_order")
