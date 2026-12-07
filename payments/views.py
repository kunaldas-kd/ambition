"""Server-to-server Razorpay Webhook receiver for automated settlement and enrolment activation."""
import json
import logging
from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import AuditLog
from courses.models import Course
from students.models import Enrolment, StudentProfile

from .models import MonthlyFeeSchedule, PaymentRecord
from .razorpay_service import (
    get_razorpay_config,
    notify_admins_razorpay_payment,
    verify_razorpay_webhook_signature,
)
from .services import clear_single_generated_due

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def razorpay_webhook_view(request):
    """Handle Razorpay `payment.captured` / `order.paid` events idempotently."""
    cfg = get_razorpay_config()
    if not cfg["webhook_secret"]:
        return JsonResponse({"error": "Razorpay webhook secret is not configured."}, status=503)

    signature = (request.META.get("HTTP_X_RAZORPAY_SIGNATURE") or "").strip()
    if not verify_razorpay_webhook_signature(request.body, signature):
        return JsonResponse({"error": "Invalid Razorpay webhook signature."}, status=400)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except Exception:
        return JsonResponse({"error": "Invalid JSON payload."}, status=400)

    event = payload.get("event") or ""
    if event not in {"payment.captured", "order.paid"}:
        return JsonResponse({"status": "ignored", "event": event})

    payment_entity = (
        payload.get("payload", {}).get("payment", {}).get("entity")
        or {}
    )
    payment_id = (payment_entity.get("id") or "").strip()
    order_id = (payment_entity.get("order_id") or "").strip()
    if not payment_id:
        return JsonResponse({"error": "Missing payment id in webhook payload."}, status=400)

    if PaymentRecord.objects.filter(payment_reference=payment_id, status=PaymentRecord.Status.PAID).exists():
        return JsonResponse({"status": "already_processed", "payment_id": payment_id})

    notes = payment_entity.get("notes") or {}
    amount_paise = payment_entity.get("amount") or 0
    amount_inr = (Decimal(amount_paise) / Decimal("100")).quantize(Decimal("0.01"))
    method_hint = (payment_entity.get("method") or "").strip()
    vpa_or_bank = (payment_entity.get("vpa") or payment_entity.get("bank") or "").strip()
    extra_detail = f" [{method_hint}{': ' + vpa_or_bank if vpa_or_bank else ''}]" if method_hint else ""

    schedule_id = notes.get("schedule_id")
    course_id = notes.get("course_id")
    student_code = (notes.get("student_code") or "").strip()
    student = StudentProfile.objects.filter(student_code=student_code).first() if student_code else None

    with transaction.atomic():
        if schedule_id and student:
            schedule = MonthlyFeeSchedule.objects.filter(pk=schedule_id, student=student).first()
            if schedule and schedule.status in {MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL}:
                pr = clear_single_generated_due(
                    schedule=schedule,
                    payment_method=PaymentRecord.Method.RAZORPAY,
                    payment_reference=payment_id,
                    notes=f"Settled via Razorpay Webhook (Order: {order_id}){extra_detail}.",
                    recorded_by=student.user,
                )
                AuditLog.record(
                    student.user,
                    "RAZORPAY_WEBHOOK_BILL_CLEARED",
                    f"Webhook cleared generated bill {schedule.month_label} ({payment_id}) for {student.student_code}.",
                    "PaymentRecord",
                    pr.id,
                )
                notify_admins_razorpay_payment(pr)
                return JsonResponse({"status": "processed", "receipt_number": pr.receipt_number})

        if course_id and student:
            course = Course.objects.filter(pk=course_id, is_active=True).first()
            if course:
                enr, _ = Enrolment.objects.get_or_create(
                    student=student,
                    course=course,
                    defaults={
                        "status": Enrolment.Status.ACTIVE,
                        "notes": f"Admitted via Razorpay Webhook ({payment_id}).",
                    },
                )
                if enr.status != Enrolment.Status.ACTIVE:
                    enr.status = Enrolment.Status.ACTIVE
                    enr.notes = f"Admitted via Razorpay Webhook ({payment_id})."
                    enr.save(update_fields=["status", "notes", "updated_at"])

                pr = PaymentRecord.objects.create(
                    student=student,
                    enrolment=enr,
                    course=course,
                    payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE,
                    coverage_label=f"One-Time Admission Fee ({course.title})",
                    total_fee=amount_inr,
                    amount_paid=amount_inr,
                    payment_date=timezone.localdate(),
                    payment_method=PaymentRecord.Method.RAZORPAY,
                    payment_reference=payment_id,
                    status=PaymentRecord.Status.PAID,
                    notes=f"Auto-captured via Razorpay Webhook (Order: {order_id}){extra_detail}.",
                    recorded_by=student.user,
                )
                AuditLog.record(
                    student.user,
                    "RAZORPAY_WEBHOOK_ADMISSION",
                    f"Webhook activated course '{course.title}' ({payment_id}) for {student.student_code}.",
                    "PaymentRecord",
                    pr.id,
                )
                notify_admins_razorpay_payment(pr)
                return JsonResponse({"status": "processed", "receipt_number": pr.receipt_number})

    return JsonResponse({"status": "ignored", "payment_id": payment_id})
