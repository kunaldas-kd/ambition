from django.contrib import admin

from .models import AuditLog, FAQ, Institution, SiteSetting, Testimonial


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ("name", "sender_email", "admin_user", "contact_phone", "is_active", "created_at")
    search_fields = ("name", "sender_email")


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    list_display = ("institute_name", "tagline", "contact_verified", "show_demo_banner", "updated_at")


@admin.register(FAQ)
class FAQAdmin(admin.ModelAdmin):
    list_display = ("question", "category", "display_order", "is_published", "is_demo")
    list_filter = ("category", "is_published", "is_demo")
    search_fields = ("question", "answer")


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("student_name", "exam_name", "is_verified", "consent_obtained", "is_published", "is_demo")
    list_filter = ("is_verified", "consent_obtained", "is_published", "is_demo")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "actor", "target_model", "target_id", "ip_address")
    list_filter = ("action", "target_model")
    search_fields = ("summary", "actor__email")
    readonly_fields = ("created_at", "actor", "action", "target_model", "target_id", "summary", "ip_address")
