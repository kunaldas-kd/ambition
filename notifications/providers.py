"""Pluggable notification channel providers with honest simulation fallback."""
from dataclasses import dataclass
import json
import logging
from urllib import error as urllib_error
from urllib import request as urllib_request

from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)


@dataclass
class ProviderResult:
    """Standardized outcome from a notification provider hand-off."""

    status: str  # "sent", "simulated", or "failed"
    provider_name: str
    provider_message_id: str = ""
    error_message: str = ""


class BaseProvider:
    channel: str = ""

    def is_configured(self) -> bool:
        return False

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> ProviderResult:
        raise NotImplementedError


class InAppProvider(BaseProvider):
    channel = "in_app"

    def is_configured(self) -> bool:
        return True

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> ProviderResult:
        return ProviderResult(
            status="sent",
            provider_name="In-App Notification Center",
            provider_message_id=f"inapp-{recipient}",
        )


class EmailProvider(BaseProvider):
    channel = "email"

    def is_configured(self) -> bool:
        backend = getattr(settings, "EMAIL_BACKEND", "")
        if "smtp" in backend.lower():
            return bool(getattr(settings, "EMAIL_HOST", ""))
        return True

    def is_smtp_live(self) -> bool:
        backend = getattr(settings, "EMAIL_BACKEND", "").lower()
        if "locmem" in backend:
            return True
        return "smtp" in backend and bool(getattr(settings, "EMAIL_HOST", ""))

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> ProviderResult:
        if not recipient:
            return ProviderResult(
                status="failed",
                provider_name="Django Email",
                error_message="Missing recipient email address.",
            )
        from_email = kwargs.get("from_email") or settings.DEFAULT_FROM_EMAIL
        reply_to = kwargs.get("reply_to")
        try:
            msg = EmailMessage(
                subject=subject or "AMBITION Government Job Academy Notification",
                body=body,
                from_email=from_email,
                to=[recipient],
                reply_to=reply_to,
            )
            sent_count = msg.send(fail_silently=False)
            if sent_count > 0:
                backend = getattr(settings, "EMAIL_BACKEND", "")
                if "console" in backend.lower() or "locmem" in backend.lower():
                    return ProviderResult(
                        status="simulated" if "console" in backend.lower() else "sent",
                        provider_name=f"Django Email ({backend.rsplit('.', 1)[-1]})",
                        provider_message_id=f"from:{from_email}",
                    )
                return ProviderResult(
                    status="sent",
                    provider_name="SMTP Email",
                    provider_message_id=f"from:{from_email}",
                )
            return ProviderResult(
                status="failed",
                provider_name="Django Email",
                error_message="Email backend returned 0 sent messages.",
            )
        except Exception as exc:  # pragma: no cover - defensive logging
            logger.exception("Email delivery failed for %s", recipient)
            return ProviderResult(
                status="failed",
                provider_name="Django Email",
                error_message=str(exc),
            )


class WhatsAppCloudProvider(BaseProvider):
    channel = "whatsapp"

    def is_configured(self) -> bool:
        return bool(
            getattr(settings, "WHATSAPP_CLOUD_API_TOKEN", "")
            and getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
        )

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> ProviderResult:
        if not recipient:
            return ProviderResult(
                status="failed",
                provider_name="WhatsApp Cloud API",
                error_message="Missing recipient WhatsApp number.",
            )
        if not self.is_configured():
            return ProviderResult(
                status="simulated",
                provider_name="WhatsApp Cloud API (Simulation Mode)",
                error_message="WhatsApp Cloud API credentials not configured; recorded in simulation mode.",
            )

        phone_number_id = settings.WHATSAPP_PHONE_NUMBER_ID
        token = settings.WHATSAPP_CLOUD_API_TOKEN
        api_version = getattr(settings, "WHATSAPP_API_VERSION", "v20.0")
        url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
        digits = "".join(ch for ch in recipient if ch.isdigit())
        if len(digits) == 10:
            digits = f"91{digits}"
        if not digits:
            return ProviderResult(
                status="failed",
                provider_name="WhatsApp Cloud API",
                error_message="Recipient WhatsApp number contains no valid digits.",
            )
        payload = json.dumps(
            {
                "messaging_product": "whatsapp",
                "to": digits,
                "type": "text",
                "text": {"body": body[:4096]},
            }
        ).encode("utf-8")
        req = urllib_request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                msg_id = ""
                if isinstance(data, dict):
                    msgs = data.get("messages") or [{}]
                    if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict):
                        msg_id = msgs[0].get("id", "")
                return ProviderResult(
                    status="sent",
                    provider_name="WhatsApp Cloud API",
                    provider_message_id=msg_id,
                )
        except (urllib_error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError, KeyError, TypeError, AttributeError) as exc:
            return ProviderResult(
                status="failed",
                provider_name="WhatsApp Cloud API",
                error_message=str(exc),
            )


class SMSProvider(BaseProvider):
    channel = "sms"

    def is_configured(self) -> bool:
        return bool(
            getattr(settings, "SMS_PROVIDER_API_KEY", "")
            and getattr(settings, "SMS_PROVIDER_ENDPOINT", "")
        )

    def send(self, recipient: str, subject: str, body: str, **kwargs) -> ProviderResult:
        if not recipient:
            return ProviderResult(
                status="failed",
                provider_name="SMS Gateway",
                error_message="Missing recipient mobile number.",
            )
        if not self.is_configured():
            return ProviderResult(
                status="simulated",
                provider_name="SMS Gateway (Simulation Mode)",
                error_message="SMS gateway credentials not configured; recorded in simulation mode.",
            )
        # Generic HTTP POST gateway integration
        payload = json.dumps(
            {
                "to": recipient,
                "sender_id": getattr(settings, "SMS_PROVIDER_SENDER_ID", "AMBTIN"),
                "message": body[:1600],
            }
        ).encode("utf-8")
        req = urllib_request.Request(
            settings.SMS_PROVIDER_ENDPOINT,
            data=payload,
            headers={
                "Authorization": f"Bearer {settings.SMS_PROVIDER_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=10) as resp:
                resp.read()
                return ProviderResult(
                    status="sent",
                    provider_name="SMS Gateway",
                    provider_message_id="sms-accepted",
                )
        except (urllib_error.URLError, TimeoutError, OSError, ValueError) as exc:
            return ProviderResult(
                status="failed",
                provider_name="SMS Gateway",
                error_message=str(exc),
            )


PROVIDERS = {
    "in_app": InAppProvider(),
    "email": EmailProvider(),
    "whatsapp": WhatsAppCloudProvider(),
    "sms": SMSProvider(),
}


def get_provider(channel: str) -> BaseProvider:
    return PROVIDERS[channel]


def get_channel_configuration_status() -> dict[str, dict]:
    """Return live configuration status for each communication provider."""
    wa = WhatsAppCloudProvider()
    sms = SMSProvider()
    email = EmailProvider()
    return {
        "in_app": {"configured": True, "mode": "Live (Database)"},
        "email": {
            "configured": email.is_smtp_live(),
            "mode": "Live (SMTP)" if email.is_smtp_live() else f"Development ({getattr(settings, 'EMAIL_BACKEND', '').rsplit('.', 1)[-1]})",
        },
        "whatsapp": {
            "configured": wa.is_configured(),
            "mode": "Live (WhatsApp Cloud API)" if wa.is_configured() else "Simulation Mode (API credentials missing)",
        },
        "sms": {
            "configured": sms.is_configured(),
            "mode": "Live (SMS Gateway)" if sms.is_configured() else "Simulation Mode (API credentials missing)",
        },
    }
