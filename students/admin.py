from django.contrib import admin

from .models import Enrolment, StudentProfile


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("student_code", "full_name", "mobile", "user", "course_interest", "is_active", "created_at")
    list_filter = ("is_active", "course_interest")
    search_fields = ("student_code", "full_name", "mobile", "user__email")


@admin.register(Enrolment)
class EnrolmentAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "batch", "status", "enrolled_at")
    list_filter = ("status", "course", "batch")
    search_fields = ("student__full_name", "student__student_code")
