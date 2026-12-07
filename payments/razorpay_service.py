"""Razorpay online payment gateway helper supporting DB/env merchant API credentials, webhooks, and admin settlement alerts."""
import base64
import hashlib
import hmac
import json
import logging
import uuid
from decimal import Decimal
from urllib import error as url_error
from urllib import request as url_request

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)


def get_razorpay_config() -> dict:
    """Return effective Razorpay API & linked settlement bank config from SiteSetting and settings/.env."""
    from core.models import SiteSetting

    site = None
    try:
        site = SiteSetting.get_solo()
    except Exception:
        site = None

    settings_enabled = bool(getattr(settings, "RAZORPAY_ENABLED", True))
    site_enabled = bool(site.razorpay_enabled) if site is not None else True
    enabled = settings_enabled and site_enabled

    key_id = (getattr(settings, "RAZORPAY_KEY_ID", "") or "").strip() or (
        (site.razorpay_key_id or "").strip() if site is not None else ""
    )
    key_secret = (getattr(settings, "RAZORPAY_KEY_SECRET", "") or "").strip() or (
        (site.razorpay_key_secret or "").strip() if site is not None else ""
    )
    webhook_secret = (getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "") or "").strip() or (
        (site.razorpay_webhook_secret or "").strip() if site is not None else ""
    )

    return {
        "enabled": enabled,
        "key_id": key_id,
        "key_secret": key_secret,
        "webhook_secret": webhook_secret,
        "has_live_keys": bool(key_id and key_secret),
        "account_label": (site.razorpay_account_label or "").strip() if site else "",
        "bank_name": (site.settlement_bank_name or "").strip() if site else "",
        "account_masked": (site.settlement_account_masked or "").strip() if site else "",
        "ifsc": (site.settlement_ifsc or "").strip() if site else "",
        "upi_id": (site.settlement_upi_id or "").strip() if site else "",
    }


def is_razorpay_active() -> bool:
    """Return True when Razorpay online payments are enabled."""
    return get_razorpay_config()["enabled"]


def has_live_razorpay_keys() -> bool:
    """Return True when live/test merchant Key ID and Key Secret are configured in DB or env."""
    return get_razorpay_config()["has_live_keys"]


def sign_sandbox_payment(order_id: str, payment_id: str) -> str:
    """Create a server-verified HMAC signature for local sandbox checkout when merchant keys are absent."""
    secret = str(settings.SECRET_KEY).encode("utf-8")
    message = f"{order_id}|{payment_id}".encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def _razorpay_auth_header(key_id: str, key_secret: str) -> str:
    raw_auth = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("ascii")
    return f"Basic {raw_auth}"


def create_razorpay_order(amount_inr: Decimal, receipt: str, notes: dict | None = None) -> dict:
    """
    Create a Razorpay order (auto-captured into the merchant's linked bank account).
    Uses live Razorpay Orders API when Key ID & Key Secret are configured, or local signed sandbox otherwise.
    """
    cfg = get_razorpay_config()
    if not cfg["enabled"]:
        raise RuntimeError("Razorpay online payment gateway is currently disabled.")
    amount_val = Decimal(amount_inr)
    if amount_val <= Decimal("0.00"):
        raise ValueError("Order amount must be greater than zero.")

    amount_paise = int((amount_val * 100).quantize(Decimal("1")))
    if not cfg["has_live_keys"]:
        order_id = f"order_test_{uuid.uuid4().hex[:14]}"
        sandbox_payment_id = f"pay_test_{uuid.uuid4().hex[:14]}"
        return {
            "mode": "sandbox",
            "id": order_id,
            "order_id": order_id,
            "amount": amount_paise,
            "currency": "INR",
            "key_id": "rzp_test_sandbox",
            "sandbox_payment_id": sandbox_payment_id,
            "sandbox_signature": sign_sandbox_payment(order_id, sandbox_payment_id),
        }

    payload = {
        "amount": amount_paise,
        "currency": "INR",
        "receipt": str(receipt)[:40],
        "payment_capture": 1,
        "notes": notes or {},
    }
    req = url_request.Request(
        "https://api.razorpay.com/v1/orders",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": _razorpay_auth_header(cfg["key_id"], cfg["key_secret"]),
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with url_request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            data["mode"] = "live"
            data["order_id"] = data.get("id", "")
            data["key_id"] = cfg["key_id"]
            return data
    except url_error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Razorpay order creation failed ({exc.code}): {body}") from exc


def fetch_razorpay_payment(payment_id: str) -> dict | None:
    """Fetch payment method/VPA/bank details from Razorpay Payments API when live keys are configured."""
    cfg = get_razorpay_config()
    if not cfg["has_live_keys"] or not payment_id or payment_id.startswith("pay_test_"):
        return None
    req = url_request.Request(
        f"https://api.razorpay.com/v1/payments/{payment_id}",
        headers={"Authorization": _razorpay_auth_header(cfg["key_id"], cfg["key_secret"])},
        method="GET",
    )
    try:
        with url_request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("Could not fetch Razorpay payment %s metadata: %s", payment_id, exc)
        return None


def test_razorpay_connection() -> tuple[bool, str]:
    """Verify configured Razorpay Key ID & Key Secret against the live Razorpay API."""
    cfg = get_razorpay_config()
    if not cfg["has_live_keys"]:
        return False, "Razorpay Key ID and Key Secret are required to verify the live API connection."
    req = url_request.Request(
        "https://api.razorpay.com/v1/orders?count=1",
        headers={"Authorization": _razorpay_auth_header(cfg["key_id"], cfg["key_secret"])},
        method="GET",
    )
    try:
        with url_request.urlopen(req, timeout=12) as resp:
            if resp.status == 200:
                return True, "Successfully connected to Razorpay Merchant API! Ready for live bank settlements."
            return False, f"Unexpected HTTP status {resp.status} from Razorpay API."
    except url_error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        return False, f"Razorpay API rejected credentials ({exc.code}): {body[:160]}"
    except Exception as exc:
        return False, f"Could not reach Razorpay API: {exc}"


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    """Verify Razorpay Checkout payment signature using HMAC-SHA256."""
    cfg = get_razorpay_config()
    if not cfg["enabled"] or not order_id or not payment_id or not signature:
        return False

    if cfg["has_live_keys"]:
        secret = cfg["key_secret"].encode("utf-8")
        message = f"{order_id}|{payment_id}".encode("utf-8")
        expected = hmac.new(secret, message, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature.strip())

    if not order_id.startswith("order_test_"):
        return False
    expected_sandbox = sign_sandbox_payment(order_id, payment_id)
    return hmac.compare_digest(expected_sandbox, signature.strip())


def verify_razorpay_webhook_signature(raw_body: bytes, signature: str) -> bool:
    """Verify X-Razorpay-Signature HMAC-SHA256 webhook signature using the configured Webhook Secret."""
    cfg = get_razorpay_config()
    secret = cfg["webhook_secret"]
    if not secret or not signature or raw_body is None:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def notify_admins_razorpay_payment(payment_record) -> int:
    """Create immediate In-App (and optional email) settlement alerts for Institute Admins."""
    from accounts.models import User
    from notifications.models import NotificationLog

    cfg = get_razorpay_config()
    admins = list(
        User.objects.filter(
            Q(role__in=[User.Role.SUPER_ADMIN, User.Role.ADMIN]) | Q(is_superuser=True),
            is_active=True,
        ).distinct()
    )
    if not admins:
        return 0

    bank_summary = ""
    if cfg["bank_name"] or cfg["account_masked"]:
        parts = [p for p in [cfg["bank_name"], cfg["account_masked"], cfg["ifsc"]] if p]
        bank_summary = f" Settlement destination: {' / '.join(parts)}."
    elif cfg["upi_id"]:
        bank_summary = f" Settlement VPA: {cfg['upi_id']}."

    subject = f"Razorpay Payment Received: INR {payment_record.amount_paid} ({payment_record.receipt_number})"
    body = (
        f"Student {payment_record.student.full_name} ({payment_record.student.student_code}) "
        f"paid INR {payment_record.amount_paid} for {payment_record.course_display} "
        f"via Razorpay (Payment ID: {payment_record.payment_reference or '-'}, "
        f"Receipt: {payment_record.receipt_number}).{bank_summary}"
    )

    sent_count = 0
    for admin_user in admins:
        NotificationLog.objects.create(
            recipient_user=admin_user,
            student=payment_record.student,
            notification_type=NotificationLog.NotificationType.ADMISSION,
            channel=NotificationLog.Channel.IN_APP,
            recipient_address=admin_user.email,
            subject=subject,
            message_body=body,
            status=NotificationLog.Status.SENT,
            provider_name="razorpay",
            provider_message_id=payment_record.payment_reference or "",
            sent_at=timezone.now(),
        )
        sent_count += 1
        try:
            send_mail(
                subject,
                body,
                getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@ambitionacademy.example"),
                [admin_user.email],
                fail_silently=True,
            )
        except Exception:
            pass
    return sent_count
