from django.contrib import admin

from .models import CampaignRecipient, CommunicationConsent, MarketingCampaign


@admin.register(CommunicationConsent)
class CommunicationConsentAdmin(admin.ModelAdmin):
    list_display = ("contact_name", "email", "mobile_number", "allow_email", "allow_whatsapp", "allow_sms", "opted_out")
    list_filter = ("opted_out", "allow_email", "allow_whatsapp", "allow_sms")
    search_fields = ("contact_name", "email", "mobile_number")


@admin.register(MarketingCampaign)
class MarketingCampaignAdmin(admin.ModelAdmin):
    list_display = ("name", "campaign_type", "audience_segment", "channel", "status", "is_simulation", "total_targeted", "sent_count")
    list_filter = ("status", "channel", "campaign_type", "is_simulation")


@admin.register(CampaignRecipient)
class CampaignRecipientAdmin(admin.ModelAdmin):
    list_display = ("campaign", "recipient_name", "recipient_address", "status", "sent_at")
    list_filter = ("status", "campaign")
