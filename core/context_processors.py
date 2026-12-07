"""Global template context processors for AMBITION."""
from django.conf import settings

from core.models import SiteSetting
from notifications.models import NotificationLog


def site_context(request):
    site = SiteSetting.get_solo()
    unread_count = 0
    if request.user.is_authenticated:
        unread_count = NotificationLog.objects.filter(
            recipient_user=request.user,
            channel=NotificationLog.Channel.IN_APP,
            is_read=False,
        ).count()
    whatsapp_number = site.whatsapp_number or getattr(settings, "AMBITION_WHATSAPP_NUMBER", "")
    portal_users = getattr(request, "portal_users", {}) or {}
    active_portal = getattr(request, "active_portal", None)
    return {
        "site_settings": site,
        "unread_notifications_count": unread_count,
        "configured_whatsapp_number": whatsapp_number,
        "portal_sessions": portal_users,
        "current_portal": active_portal,
    }
