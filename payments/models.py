"""Controlled fee and manual/offline payment tracking models (no raw card storage)."""
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel


class PaymentRecord(TimeStampedModel):
    """Fee payment and receipt record for an enrolled student."""

    class Status(models.TextChoices):
        PAID = "paid", "Paid"
        PARTIAL = "partial", "Partially Paid"
        PENDING = "pending", "Pending"
        REFUNDED = "refunded", "Refunded"
        FAILED = "failed", "Failed"

    class Method(models.TextChoices):
        RAZORPAY = "razorpay", "Online — Razorpay (Card / UPI / NetBanking)"
        CASH = "cash", "Offline — Cash (Institute Desk)"
        GOOGLE_PAY = "google_pay", "Online — Google Pay (GPay Desk)"
        PHONEPE = "phonepe", "Online — PhonePe (Desk)"
        UPI_OFFLINE = "upi_offline", "Online — Other UPI / QR (Desk)"
        BANK_TRANSFER = "bank_transfer", "Online — Bank Transfer / NEFT / IMPS"
        CHEQUE = "cheque", "Offline — Cheque"

    ONLINE_METHODS = (
        Method.RAZORPAY,
        Method.GOOGLE_PAY,
        Method.PHONEPE,
        Method.UPI_OFFLINE,
        Method.BANK_TRANSFER,
    )
    OFFLINE_METHODS = (
        Method.CASH,
        Method.CHEQUE,
    )

    class PaymentPlan(models.TextChoices):
        ADMISSION_FEE = "admission_fee", "One-Time Admission Fee"
        COURSE_LUMPSUM = "course_lumpsum", "Course / General Fee"
        SINGLE_MONTH = "single_month", "Single Month Fee"
        MULTI_MONTH = "multi_month", "Multi-Month Payment"
        ARREARS_SETTLEMENT = "arrears_settlement", "Missed Months / Arrears Settlement"
        ANNUAL_ADVANCE = "annual_advance", "Annual / Multi-Month Advance"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    enrolment = models.ForeignKey(
        "students.Enrolment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    receipt_number = models.CharField(max_length=40, unique=True, blank=True)
    payment_plan = models.CharField(
        max_length=30,
        choices=PaymentPlan.choices,
        default=PaymentPlan.COURSE_LUMPSUM,
        db_index=True,
    )
    billing_start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    billing_start_month = models.PositiveSmallIntegerField(null=True, blank=True)
    months_covered = models.PositiveSmallIntegerField(default=1)
    monthly_fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    coverage_label = models.CharField(
        max_length=160,
        blank=True,
        help_text="e.g., Jan 2026 or Jan 2026 - Apr 2026 (4 Months) or Jan 2026 - Dec 2026 (1 Year Advance).",
    )
    total_fee = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    payment_date = models.DateField(default=timezone.localdate, db_index=True)
    payment_method = models.CharField(
        max_length=30,
        choices=Method.choices,
        default=Method.CASH,
    )
    payment_reference = models.CharField(max_length=120, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PAID,
        db_index=True,
    )
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )

    class Meta:
        ordering = ["-payment_date", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = f"RCPT-{timezone.localdate().strftime('%Y%m')}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    @property
    def course_display(self) -> str:
        return self.course.title if self.course_id else "Institute Admission"

    @property
    def is_online_method(self) -> bool:
        return self.payment_method in self.ONLINE_METHODS

    @property
    def collection_mode(self) -> str:
        if self.payment_method == self.Method.RAZORPAY:
            return "Online (Razorpay)"
        return "Online (Desk)" if self.is_online_method else "Offline"

    @property
    def pending_balance(self) -> Decimal:
        if self.status in {self.Status.REFUNDED, self.Status.FAILED}:
            return Decimal("0.00")
        balance = self.total_fee - self.amount_paid
        return balance if balance > Decimal("0.00") else Decimal("0.00")

    def __str__(self) -> str:
        return f"{self.receipt_number} - {self.student.full_name} (INR {self.amount_paid})"


class MonthlyFeeSchedule(TimeStampedModel):
    """Tracks month-by-month billing window (last week of fee month -> first week of next month), arrears & advance."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PARTIAL = "partial", "Partially Paid"
        PAID = "paid", "Paid"
        WAIVED = "waived", "Waived"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="monthly_fee_schedules",
    )
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.CASCADE,
        related_name="monthly_fee_schedules",
    )
    enrolment = models.ForeignKey(
        "students.Enrolment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monthly_fee_schedules",
    )
    billing_year = models.PositiveSmallIntegerField(db_index=True)
    billing_month = models.PositiveSmallIntegerField(db_index=True)
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    window_start_date = models.DateField(help_text="Collection window opens (last week of the billing month, e.g., 25th).")
    due_date = models.DateField(help_text="Grace due date (first week of following month, e.g., 7th).")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    payment_record = models.ForeignKey(
        PaymentRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="monthly_entries",
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        unique_together = [("student", "course", "billing_year", "billing_month")]
        ordering = ["-billing_year", "-billing_month", "student__full_name"]
        indexes = [
            models.Index(fields=["billing_year", "billing_month", "status"]),
        ]

    @property
    def month_label(self) -> str:
        from datetime import date
        return date(self.billing_year, self.billing_month, 1).strftime("%b %Y")

    @property
    def pending_amount(self) -> Decimal:
        bal = self.fee_amount - self.amount_paid
        return bal if bal > Decimal("0.00") else Decimal("0.00")

    @property
    def window_display(self) -> str:
        return f"{self.window_start_date.strftime('%d %b')} - {self.due_date.strftime('%d %b %Y')}"

    def is_overdue_as_of(self, ref_date=None) -> bool:
        ref = ref_date or timezone.localdate()
        return self.status in {self.Status.PENDING, self.Status.PARTIAL} and ref > self.due_date

    def is_window_open_as_of(self, ref_date=None) -> bool:
        ref = ref_date or timezone.localdate()
        return self.status in {self.Status.PENDING, self.Status.PARTIAL} and self.window_start_date <= ref <= self.due_date

    @property
    def is_overdue(self) -> bool:
        return self.is_overdue_as_of()

    @property
    def is_window_open(self) -> bool:
        return self.is_window_open_as_of()

    def __str__(self) -> str:
        return f"{self.student.full_name} - {self.month_label} ({self.get_status_display()})"
