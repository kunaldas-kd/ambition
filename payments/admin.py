from django.contrib import admin

from .models import MonthlyFeeSchedule, PaymentRecord


@admin.register(PaymentRecord)
class PaymentRecordAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "student", "course", "payment_plan", "coverage_label", "total_fee", "amount_paid", "payment_date", "payment_method", "status")
    list_filter = ("status", "payment_plan", "payment_method", "payment_date")
    search_fields = ("receipt_number", "student__full_name", "student__student_code", "payment_reference", "coverage_label")


@admin.register(MonthlyFeeSchedule)
class MonthlyFeeScheduleAdmin(admin.ModelAdmin):
    list_display = ("student", "course", "billing_year", "billing_month", "fee_amount", "amount_paid", "window_start_date", "due_date", "status")
    list_filter = ("status", "billing_year", "billing_month", "course")
    search_fields = ("student__full_name", "student__student_code", "course__title")
