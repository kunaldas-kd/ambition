from django.contrib import admin

from .models import Batch, ClassSession, StudentAttendance


@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "course", "learning_mode", "start_date", "is_active", "is_archived")
    list_filter = ("course", "learning_mode", "is_active", "is_archived")
    search_fields = ("name", "code")


@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    list_display = ("session_date", "start_time", "batch", "subject", "topic", "mode", "status")
    list_filter = ("status", "mode", "session_date", "batch")
    search_fields = ("topic", "batch__name", "subject__name")


@admin.register(StudentAttendance)
class StudentAttendanceAdmin(admin.ModelAdmin):
    list_display = ("attendance_date", "batch", "student", "status", "session", "marked_by")
    list_filter = ("status", "attendance_date", "batch")
    search_fields = ("student__full_name", "student__student_code", "batch__name")
