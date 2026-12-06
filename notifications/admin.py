from django.contrib import admin

from .models import NotificationLog, NotificationPreference, NotificationTemplate, ReminderSetting


@admin.register(ReminderSetting)
class ReminderSettingAdmin(admin.ModelAdmin):
    list_display = ("is_enabled", "send_time", "send_email", "send_whatsapp", "send_sms", "send_in_app", "last_run_date")


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "class_reminder_email", "class_reminder_whatsapp", "class_reminder_sms", "class_reminder_in_app")


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "channel", "is_active", "updated_at")


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "recipient_user", "channel", "notification_type", "status", "provider_name")
    list_filter = ("channel", "status", "notification_type")
    search_fields = ("recipient_address", "recipient_user__email", "dedup_key")
