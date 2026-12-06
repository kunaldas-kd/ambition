"""Billing cycle helpers for last-week-to-first-week collection window, arrears & multi-month advance payments."""
import calendar
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from students.models import Enrolment

from .models import MonthlyFeeSchedule, PaymentRecord


def compute_month_billing_window(
    year: int,
    month: int,
    window_start_day: int = 25,
    next_month_due_day: int = 7,
) -> tuple[date, date]:
    """
    Compute collection window for (year, month):
    Opens in the last week of the fee month (e.g., Jan 25) and ends in the first week of the next month (e.g., Feb 7).
    """
    max_curr_day = calendar.monthrange(year, month)[1]
    start_day = max(1, min(window_start_day, max_curr_day))
    window_start = date(year, month, start_day)

    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    max_next_day = calendar.monthrange(next_year, next_month)[1]
    end_day = max(1, min(next_month_due_day, max_next_day))
    due_date = date(next_year, next_month, end_day)
    return window_start, due_date


def iter_billing_months(start_year: int, start_month: int, months_count: int) -> list[tuple[int, int]]:
    """Return consecutive (year, month) pairs starting at (start_year, start_month)."""
    months: list[tuple[int, int]] = []
    y, m = start_year, start_month
    for _ in range(max(1, months_count)):
        months.append((y, m))
        if m == 12:
            y, m = y + 1, 1
        else:
            m += 1
    return months


def format_month_range(start_year: int, start_month: int, months_count: int, plan: str = "") -> str:
    months = iter_billing_months(start_year, start_month, months_count)
    first_lbl = date(months[0][0], months[0][1], 1).strftime("%b %Y")
    if len(months) == 1:
        return f"{first_lbl} (1 Month)"
    last_lbl = date(months[-1][0], months[-1][1], 1).strftime("%b %Y")
    if plan == PaymentRecord.PaymentPlan.ANNUAL_ADVANCE or months_count >= 12:
        return f"{first_lbl} - {last_lbl} ({months_count} Months Advance)"
    return f"{first_lbl} - {last_lbl} ({months_count} Months)"


def generate_monthly_dues(
    course,
    year: int,
    month: int,
    monthly_fee: Decimal,
    *,
    student=None,
    window_start_day: int = 25,
    next_month_due_day: int = 7,
) -> dict:
    """Create MonthlyFeeSchedule entries for one student or all active enrolled students of a course."""
    window_start, due_date = compute_month_billing_window(year, month, window_start_day, next_month_due_day)
    enrolments_qs = Enrolment.objects.filter(course=course, status=Enrolment.Status.ACTIVE).select_related("student")
    if student is not None:
        enrolments_qs = enrolments_qs.filter(student=student)
    targets = [(e.student, e) for e in enrolments_qs]
    if student is not None and not targets:
        targets = [(student, None)]

    created = 0
    skipped = 0
    with transaction.atomic():
        for stu, enr in targets:
            _, was_created = MonthlyFeeSchedule.objects.get_or_create(
                student=stu,
                course=course,
                billing_year=year,
                billing_month=month,
                defaults={
                    "enrolment": enr,
                    "fee_amount": monthly_fee,
                    "window_start_date": window_start,
                    "due_date": due_date,
                    "status": MonthlyFeeSchedule.Status.PENDING,
                },
            )
            if was_created:
                created += 1
            else:
                skipped += 1
    return {"created": created, "skipped": skipped, "window_start": window_start, "due_date": due_date}


@transaction.atomic
def record_multi_month_payment(
    *,
    student,
    course,
    start_year: int,
    start_month: int,
    months_count: int,
    monthly_fee: Decimal,
    amount_paid: Decimal,
    payment_date: date | None = None,
    payment_method: str = PaymentRecord.Method.CASH,
    payment_reference: str = "",
    notes: str = "",
    recorded_by=None,
    window_start_day: int = 25,
    next_month_due_day: int = 7,
) -> PaymentRecord:
    """
    Record a single payment covering 1 month, multiple missed months (arrears), or 12+ months (1-year advance),
    and allocate the paid amount across each MonthlyFeeSchedule entry.
    """
    pay_date = payment_date or timezone.localdate()
    enrolment = Enrolment.objects.filter(student=student, course=course).first()
    months = iter_billing_months(start_year, start_month, months_count)

    entries: list[MonthlyFeeSchedule] = []
    has_overdue = False
    has_advance = False
    total_due = Decimal("0.00")

    for y, m in months:
        w_start, due_dt = compute_month_billing_window(y, m, window_start_day, next_month_due_day)
        entry, _ = MonthlyFeeSchedule.objects.get_or_create(
            student=student,
            course=course,
            billing_year=y,
            billing_month=m,
            defaults={
                "enrolment": enrolment,
                "fee_amount": monthly_fee,
                "window_start_date": w_start,
                "due_date": due_dt,
                "status": MonthlyFeeSchedule.Status.PENDING,
            },
        )
        if entry.status in {MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL}:
            total_due += entry.pending_amount
        else:
            # Already paid month re-referenced; keep accounting honest
            total_due += Decimal("0.00")

        if pay_date > entry.due_date:
            has_overdue = True
        if pay_date < entry.window_start_date:
            has_advance = True
        entries.append(entry)

    if total_due <= Decimal("0.00"):
        raise ValueError("All selected months are already paid or waived. No pending dues remain for this range.")

    if amount_paid <= Decimal("0.00"):
        raise ValueError("Amount paid must be greater than zero. Use 'Generate Dues' to create unpaid monthly schedules.")

    if months_count >= 12 or (has_advance and months_count > 1):
        plan = PaymentRecord.PaymentPlan.ANNUAL_ADVANCE
    elif has_overdue and months_count > 1:
        plan = PaymentRecord.PaymentPlan.ARREARS_SETTLEMENT
    elif months_count > 1:
        plan = PaymentRecord.PaymentPlan.MULTI_MONTH
    else:
        plan = PaymentRecord.PaymentPlan.SINGLE_MONTH

    if amount_paid > total_due:
        raise ValueError(f"Amount paid (INR {amount_paid}) cannot exceed total fee for selected months (INR {total_due}).")

    rec_status = PaymentRecord.Status.PAID if amount_paid >= total_due else (
        PaymentRecord.Status.PARTIAL if amount_paid > Decimal("0.00") else PaymentRecord.Status.PENDING
    )
    coverage = format_month_range(start_year, start_month, months_count, plan=plan)

    pr = PaymentRecord.objects.create(
        student=student,
        enrolment=enrolment,
        course=course,
        payment_plan=plan,
        billing_start_year=start_year,
        billing_start_month=start_month,
        months_covered=months_count,
        monthly_fee=monthly_fee,
        coverage_label=coverage,
        total_fee=total_due,
        amount_paid=amount_paid,
        payment_date=pay_date,
        payment_method=payment_method,
        payment_reference=payment_reference,
        status=rec_status,
        notes=notes,
        recorded_by=recorded_by,
    )

    remaining = amount_paid
    for entry in entries:
        if entry.status in {MonthlyFeeSchedule.Status.PAID, MonthlyFeeSchedule.Status.WAIVED}:
            continue
        needed = entry.pending_amount
        if remaining <= Decimal("0.00"):
            break
        alloc = min(remaining, needed)
        entry.amount_paid = entry.amount_paid + alloc
        entry.payment_record = pr
        if entry.amount_paid >= entry.fee_amount:
            entry.status = MonthlyFeeSchedule.Status.PAID
        elif entry.amount_paid > Decimal("0.00"):
            entry.status = MonthlyFeeSchedule.Status.PARTIAL
        entry.save(update_fields=["amount_paid", "status", "payment_record", "updated_at"])
        remaining -= alloc

    return pr


@transaction.atomic
def settle_pending_monthly_dues(
    *,
    student,
    course,
    amount_paid: Decimal | None = None,
    payment_date: date | None = None,
    payment_method: str = PaymentRecord.Method.CASH,
    payment_reference: str = "",
    notes: str = "",
    recorded_by=None,
) -> PaymentRecord:
    """Settle all pending/partial MonthlyFeeSchedule dues for a student in a single combined receipt."""
    pay_date = payment_date or timezone.localdate()
    pending_entries = list(
        MonthlyFeeSchedule.objects.filter(
            student=student,
            course=course,
            status__in=[MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL],
        ).order_by("billing_year", "billing_month")
    )
    if not pending_entries:
        raise ValueError("No pending or partial monthly dues found for this student and course.")

    total_due = sum((e.pending_amount for e in pending_entries), Decimal("0.00"))
    paid_val = total_due if amount_paid is None else amount_paid
    if paid_val <= Decimal("0.00") or paid_val > total_due:
        raise ValueError(f"Amount paid must be between 0.01 and total pending dues (INR {total_due}).")

    first = pending_entries[0]
    last = pending_entries[-1]
    months_count = len(pending_entries)
    plan = (
        PaymentRecord.PaymentPlan.ARREARS_SETTLEMENT
        if any(e.is_overdue_as_of(pay_date) for e in pending_entries)
        else (PaymentRecord.PaymentPlan.MULTI_MONTH if months_count > 1 else PaymentRecord.PaymentPlan.SINGLE_MONTH)
    )
    if months_count == 1:
        coverage = f"{first.month_label} (1 Month)"
    elif plan == PaymentRecord.PaymentPlan.ARREARS_SETTLEMENT:
        coverage = f"{first.month_label} - {last.month_label} ({months_count} Months Arrears)"
    else:
        coverage = f"{first.month_label} - {last.month_label} ({months_count} Months)"

    enrolment = Enrolment.objects.filter(student=student, course=course).first()
    rec_status = PaymentRecord.Status.PAID if paid_val >= total_due else PaymentRecord.Status.PARTIAL
    pr = PaymentRecord.objects.create(
        student=student,
        enrolment=enrolment,
        course=course,
        payment_plan=plan,
        billing_start_year=first.billing_year,
        billing_start_month=first.billing_month,
        months_covered=months_count,
        monthly_fee=first.fee_amount,
        coverage_label=coverage,
        total_fee=total_due,
        amount_paid=paid_val,
        payment_date=pay_date,
        payment_method=payment_method,
        payment_reference=payment_reference,
        status=rec_status,
        notes=notes or "Combined settlement of pending monthly dues.",
        recorded_by=recorded_by,
    )

    remaining = paid_val
    for entry in pending_entries:
        if remaining <= Decimal("0.00"):
            break
        needed = entry.pending_amount
        alloc = min(remaining, needed)
        entry.amount_paid = entry.amount_paid + alloc
        entry.payment_record = pr
        entry.status = MonthlyFeeSchedule.Status.PAID if entry.amount_paid >= entry.fee_amount else MonthlyFeeSchedule.Status.PARTIAL
        entry.save(update_fields=["amount_paid", "status", "payment_record", "updated_at"])
        remaining -= alloc

    return pr
