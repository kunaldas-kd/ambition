from django.contrib import admin

from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("student_name", "mobile_number", "interested_exam", "preferred_course", "learning_mode", "status", "created_at")
    list_filter = ("status", "learning_mode", "preferred_course")
    search_fields = ("student_name", "mobile_number", "interested_exam")
