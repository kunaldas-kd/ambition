"""Student portal views (strictly isolated to the logged-in student's own records)."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from academics.models import Batch, ClassSession, StudentAttendance
from academics.services import summarize_student_attendance
from accounts.models import User
from assessments.models import TestAttempt
from assessments.services import student_eligible_tests_queryset
from core.models import AuditLog, SiteSetting
from core.permissions import role_required
from core.validators import normalize_indian_mobile
from courses.models import Course, StudentTopicProgress, SyllabusChapter, SyllabusTopic, SyllabusVersion
from courses.syllabus_ai import build_syllabus_visualization
from marketing.models import CommunicationConsent
from materials.models import Material
from notices.models import Notice
from notifications.models import NotificationLog, NotificationPreference
from payments.models import MonthlyFeeSchedule, PaymentRecord
from payments.razorpay_service import (
    create_razorpay_order,
    fetch_razorpay_payment,
    has_live_razorpay_keys,
    is_razorpay_active,
    notify_admins_razorpay_payment,
    verify_razorpay_signature,
)
from payments.services import (
    auto_generate_monthly_bills_as_of,
    clear_single_generated_due,
    get_enabled_payment_methods,
)
from results.models import Alumni

from .models import Enrolment, StudentProfile


def _get_student_or_403(request) -> StudentProfile:
    if not hasattr(request.user, "student_profile"):
        raise PermissionDenied("Student profile not found.")
    return request.user.student_profile


@login_required
@role_required(User.Role.STUDENT)
def student_dashboard_view(request):
    student = _get_student_or_403(request)
    enrolments = list(
        Enrolment.objects.filter(student=student, status=Enrolment.Status.ACTIVE)
        .select_related("course", "course__category", "batch")
    )
    course_ids = [e.course_id for e in enrolments]
    batch_ids = [e.batch_id for e in enrolments if e.batch_id]

    today = timezone.localdate()
    tomorrow = today + timedelta(days=1)

    upcoming_classes = ClassSession.objects.filter(
        batch_id__in=batch_ids,
        session_date__gte=today,
        status__in=[ClassSession.Status.SCHEDULED, ClassSession.Status.RESCHEDULED],
    ).select_related("batch", "subject", "faculty")[:6]

    tomorrow_reminders = NotificationLog.objects.filter(
        recipient_user=request.user,
        notification_type=NotificationLog.NotificationType.CLASS_REMINDER,
        class_session__session_date=tomorrow,
    ).exclude(status=NotificationLog.Status.FAILED).select_related("class_session", "class_session__subject")[:5]

    materials = Material.objects.filter(is_active=True).filter(
        Q(course_id__in=course_ids) | Q(is_public=True)
    )[:6]
    notices = Notice.objects.filter(is_published=True, status=Notice.Status.ACTIVE)[:5]

    eligible_tests = student_eligible_tests_queryset(student)
    attempted_test_ids = set(
        TestAttempt.objects.filter(
            student=student,
            status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
        ).values_list("mock_test_id", flat=True)
    )
    pending_tests = [t for t in eligible_tests if t.id not in attempted_test_ids or t.allow_retake][:4]

    recent_results = TestAttempt.objects.filter(
        student=student,
        status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
    ).select_related("mock_test")[:5]

    avg_accuracy = (
        TestAttempt.objects.filter(
            student=student,
            status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
        ).aggregate(avg=Avg("accuracy_percent"))["avg"]
        or 0
    )

    notifications = NotificationLog.objects.filter(
        recipient_user=request.user,
        channel=NotificationLog.Channel.IN_APP,
    )[:6]

    return render(
        request,
        "students/dashboard.html",
        {
            "student": student,
            "enrolments": enrolments,
            "upcoming_classes": upcoming_classes,
            "tomorrow_reminders": tomorrow_reminders,
            "materials": materials,
            "notices": notices,
            "pending_tests": pending_tests,
            "recent_results": recent_results,
            "avg_accuracy": round(float(avg_accuracy), 1),
            "notifications": notifications,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
def student_courses_view(request):
    student = _get_student_or_403(request)
    enrolments = Enrolment.objects.filter(student=student).select_related("course", "course__category", "batch")
    return render(request, "students/courses.html", {"student": student, "enrolments": enrolments})


@login_required
@role_required(User.Role.STUDENT)
def student_syllabus_view(request, course_id):
    student = _get_student_or_403(request)
    has_access = Enrolment.objects.filter(
        student=student,
        course_id=course_id,
        status__in=[Enrolment.Status.ACTIVE, Enrolment.Status.COMPLETED],
    ).exists()
    course = get_object_or_404(Course, pk=course_id, is_active=True)
    if not has_access and not course.is_published:
        raise PermissionDenied("You are not enrolled in this course.")

    versions = list(
        course.syllabus_versions.filter(
            status__in=[SyllabusVersion.Status.PUBLISHED, SyllabusVersion.Status.ARCHIVED]
        ).order_by("-published_at", "-updated_at")
    )
    selected_version = None
    ver_label = request.GET.get("version")
    if ver_label:
        selected_version = next((v for v in versions if v.version_label == ver_label), None)
    if not selected_version:
        selected_version = next(
            (v for v in versions if v.status == SyllabusVersion.Status.PUBLISHED),
            versions[0] if versions else None,
        )

    return render(
        request,
        "students/syllabus.html",
        {
            "student": student,
            "course": course,
            "versions": versions,
            "selected_version": selected_version,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def toggle_topic_progress_api(request, course_id, topic_id):
    student = _get_student_or_403(request)
    course = get_object_or_404(Course, pk=course_id, is_active=True)
    has_access = Enrolment.objects.filter(
        student=student,
        course_id=course_id,
        status__in=[Enrolment.Status.ACTIVE, Enrolment.Status.COMPLETED],
    ).exists()
    if not has_access and not course.is_published:
        return JsonResponse({"error": "You are not enrolled in this course."}, status=403)
    topic = get_object_or_404(
        SyllabusTopic.objects.select_related("chapter__syllabus_version"),
        pk=topic_id,
        chapter__syllabus_version__course_id=course_id,
        chapter__syllabus_version__status__in=[SyllabusVersion.Status.PUBLISHED, SyllabusVersion.Status.ARCHIVED],
    )
    prog, created = StudentTopicProgress.objects.get_or_create(
        student=student,
        topic=topic,
        defaults={"is_completed": True},
    )
    if not created:
        prog.is_completed = not prog.is_completed
        prog.save(update_fields=["is_completed", "updated_at"])

    sv = topic.chapter.syllabus_version
    total_topics = SyllabusTopic.objects.filter(chapter__syllabus_version=sv).count()
    completed_count = StudentTopicProgress.objects.filter(
        student=student,
        is_completed=True,
        topic__chapter__syllabus_version=sv,
    ).count()
    percent = round((completed_count / total_topics) * 100, 1) if total_topics else 0.0
    return JsonResponse(
        {
            "completed": prog.is_completed,
            "completed_count": completed_count,
            "total_topics": total_topics,
            "percent": percent,
        }
    )


@login_required
@role_required(User.Role.STUDENT)
def student_timetable_view(request):
    student = _get_student_or_403(request)
    batch_ids = list(
        Enrolment.objects.filter(
            student=student,
            status=Enrolment.Status.ACTIVE,
            batch__isnull=False,
            batch__is_archived=False,
            batch__is_active=True,
        )
        .values_list("batch_id", flat=True)
    )
    today = timezone.localdate()
    upcoming = ClassSession.objects.filter(batch_id__in=batch_ids, session_date__gte=today).select_related(
        "batch", "batch__course", "subject", "faculty"
    )
    past = ClassSession.objects.filter(batch_id__in=batch_ids, session_date__lt=today).select_related(
        "batch", "batch__course", "subject", "faculty"
    ).order_by("-session_date", "-start_time")[:15]
    return render(
        request,
        "students/timetable.html",
        {"student": student, "upcoming": upcoming, "past": past},
    )


@login_required
@role_required(User.Role.STUDENT)
def student_materials_view(request):
    student = _get_student_or_403(request)
    course_ids = list(
        Enrolment.objects.filter(student=student, status=Enrolment.Status.ACTIVE).values_list("course_id", flat=True)
    )
    materials = Material.objects.filter(is_active=True).filter(
        Q(course_id__in=course_ids) | Q(is_public=True)
    ).select_related("course", "subject", "category")
    return render(request, "students/materials.html", {"student": student, "materials": materials})


@login_required
@role_required(User.Role.STUDENT)
def student_tests_and_results_view(request):
    student = _get_student_or_403(request)
    tests = student_eligible_tests_queryset(student)
    attempts = TestAttempt.objects.filter(student=student).select_related("mock_test").order_by("-started_at")
    return render(
        request,
        "students/tests_results.html",
        {"student": student, "tests": tests, "attempts": attempts},
    )


@login_required
@role_required(User.Role.STUDENT)
def student_payments_view(request):
    from decimal import Decimal

    student = _get_student_or_403(request)
    site = SiteSetting.get_solo()
    auto_generate_monthly_bills_as_of(student=student)
    payments = PaymentRecord.objects.filter(student=student).select_related("course", "enrolment").prefetch_related("monthly_entries")
    monthly_schedules = list(
        MonthlyFeeSchedule.objects.filter(student=student)
        .select_related("course", "payment_record")
        .order_by("billing_year", "billing_month")
    )
    today = timezone.localdate()
    pending_arrears_total = sum(
        (m.pending_amount for m in monthly_schedules if m.status in {MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL}),
        Decimal("0.00"),
    )
    overdue_count = sum(1 for m in monthly_schedules if m.is_overdue_as_of(today))
    return render(
        request,
        "students/payments.html",
        {
            "student": student,
            "payments": payments,
            "monthly_schedules": monthly_schedules,
            "pending_arrears_total": pending_arrears_total,
            "overdue_count": overdue_count,
            "billing_start_date": site.billing_start_date,
            "default_monthly_fee": site.default_monthly_fee,
            "razorpay_active": is_razorpay_active(),
            "razorpay_live_mode": has_live_razorpay_keys(),
        },
    )


@login_required
@role_required(User.Role.STUDENT)
def student_payment_receipt_view(request, pk):
    """Display the logged-in student's own fee receipt without leaving /student/ portal scope."""
    student = _get_student_or_403(request)
    payment = get_object_or_404(
        PaymentRecord.objects.select_related("student", "course", "recorded_by"),
        pk=pk,
    )
    if payment.student_id != student.id:
        raise PermissionDenied("Cannot view another student's receipt.")
    return render(request, "admin_dashboard/payment_receipt.html", {"payment": payment})


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["GET", "POST"])
def student_notifications_view(request):
    student = _get_student_or_403(request)
    pref = NotificationPreference.for_user(request.user)
    consent = CommunicationConsent.objects.filter(user=request.user).order_by("-updated_at", "-id").first()
    if not consent:
        consent = CommunicationConsent.objects.create(
            user=request.user,
            contact_name=student.full_name,
            email=request.user.email,
            mobile_number=student.mobile,
            consent_source="student_portal",
        )

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "mark_all_read":
            NotificationLog.objects.filter(
                recipient_user=request.user,
                channel=NotificationLog.Channel.IN_APP,
                is_read=False,
            ).update(is_read=True)
            messages.success(request, "All in-app notifications marked as read.")
        elif action == "save_preferences":
            pref.class_reminder_in_app = bool(request.POST.get("class_reminder_in_app"))
            pref.class_reminder_email = bool(request.POST.get("class_reminder_email"))
            pref.class_reminder_whatsapp = bool(request.POST.get("class_reminder_whatsapp"))
            pref.class_reminder_sms = bool(request.POST.get("class_reminder_sms"))
            wa_num = (request.POST.get("whatsapp_number") or "").strip()
            if wa_num:
                try:
                    pref.whatsapp_number = normalize_indian_mobile(wa_num)
                except Exception as exc:
                    messages.error(request, str(exc))
                    return redirect("students:notifications")
            else:
                pref.whatsapp_number = ""
            pref.save()

            # Separate marketing consent preferences (sync across any duplicate rows for this user)
            allow_email = bool(request.POST.get("marketing_email"))
            allow_wa = bool(request.POST.get("marketing_whatsapp"))
            allow_sms = bool(request.POST.get("marketing_sms"))
            opted_out = not (allow_email or allow_wa or allow_sms)
            opted_out_at = timezone.now() if opted_out else None
            CommunicationConsent.objects.filter(user=request.user).update(
                allow_email=allow_email,
                allow_whatsapp=allow_wa,
                allow_sms=allow_sms,
                opted_out=opted_out,
                opted_out_at=opted_out_at,
            )
            consent.refresh_from_db()
            messages.success(request, "Communication and reminder preferences updated.")
        return redirect("students:notifications")

    logs = NotificationLog.objects.filter(recipient_user=request.user).select_related("class_session")[:40]
    return render(
        request,
        "students/notifications.html",
        {
            "student": student,
            "pref": pref,
            "consent": consent,
            "logs": logs,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["GET", "POST"])
def student_profile_view(request):
    student = _get_student_or_403(request)
    if request.method == "POST":
        full_name = (request.POST.get("full_name") or "").strip()
        mobile = (request.POST.get("mobile") or "").strip()
        address = (request.POST.get("address") or "").strip()
        education_info = (request.POST.get("education_info") or "").strip()

        if not full_name:
            messages.error(request, "Full name is required.")
            return redirect("students:profile")

        try:
            normalized_mobile = normalize_indian_mobile(mobile)
        except Exception as exc:
            messages.error(request, str(exc))
            return redirect("students:profile")

        student.full_name = full_name
        student.mobile = normalized_mobile
        student.address = address
        student.education_info = education_info
        if "profile_photo" in request.FILES:
            student.profile_photo = request.FILES["profile_photo"]
        try:
            student.full_clean()
            student.save()
        except Exception as exc:
            messages.error(request, f"Profile update failed: {exc}")
            return redirect("students:profile")

        request.user.full_name = full_name
        request.user.mobile_number = normalized_mobile
        request.user.save(update_fields=["full_name", "mobile_number", "updated_at"])
        pref = NotificationPreference.for_user(request.user)
        pref.whatsapp_number = normalized_mobile
        pref.save(update_fields=["whatsapp_number", "updated_at"])
        CommunicationConsent.objects.filter(user=request.user).update(
            contact_name=full_name,
            mobile_number=normalized_mobile,
        )
        messages.success(request, "Profile updated successfully.")
        return redirect("students:profile")

    return render(request, "students/profile.html", {"student": student})


@login_required
@role_required(User.Role.STUDENT)
def student_attendance_view(request):
    student = _get_student_or_403(request)
    records = StudentAttendance.objects.filter(student=student).select_related("batch", "batch__course", "session")
    summary = summarize_student_attendance(records)
    return render(
        request,
        "students/attendance.html",
        {
            "student": student,
            "records": records[:60],
            "summary": summary,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["GET", "POST"])
def student_alumni_submit_view(request):
    """Allow a logged-in student to upload their placement photo/poster and job details for Admin review."""
    from core.validators import parse_int_id

    student = _get_student_or_403(request)
    existing = Alumni.objects.filter(student=student).first()
    latest_enr = student.enrolments.select_related("course", "batch").first()

    form_data = {
        "passing_year": existing.passing_year if existing else timezone.localdate().year,
        "exam_cleared": existing.exam_cleared if existing else "",
        "job_title": existing.job_title if existing else "",
        "organization": existing.organization if existing else "",
        "job_category": existing.job_category if existing else "",
        "rank_or_roll": existing.rank_or_roll if existing else "",
        "course_id": existing.course_id if existing else (latest_enr.course_id if latest_enr else student.course_interest_id),
        "batch_label": existing.batch_label if existing else (latest_enr.batch.name if latest_enr and latest_enr.batch else ""),
        "testimonial_quote": existing.testimonial_quote if existing else "",
        "consent_obtained": existing.consent_obtained if existing else True,
    }

    if request.method == "POST":
        exam_cleared = (request.POST.get("exam_cleared") or "").strip()
        job_title = (request.POST.get("job_title") or "").strip()
        organization = (request.POST.get("organization") or "").strip()
        job_category = (request.POST.get("job_category") or "").strip()
        rank_or_roll = (request.POST.get("rank_or_roll") or "").strip()
        batch_label = (request.POST.get("batch_label") or "").strip()
        testimonial_quote = (request.POST.get("testimonial_quote") or "").strip()
        consent_obtained = bool(request.POST.get("consent_obtained"))
        course_id = parse_int_id(request.POST.get("course_id"))
        raw_year = (request.POST.get("passing_year") or "").strip()

        form_data.update(
            {
                "passing_year": raw_year,
                "exam_cleared": exam_cleared,
                "job_title": job_title,
                "organization": organization,
                "job_category": job_category,
                "rank_or_roll": rank_or_roll,
                "course_id": course_id,
                "batch_label": batch_label,
                "testimonial_quote": testimonial_quote,
                "consent_obtained": consent_obtained,
            }
        )

        try:
            passing_year = int(raw_year)
            if passing_year < 1990 or passing_year > 2050:
                raise ValueError
        except ValueError:
            messages.error(request, "Please enter a valid passing year between 1990 and 2050.")
            return render(
                request,
                "students/alumni_submit.html",
                {"student": student, "existing_alumni": existing, "form_data": form_data, "courses": Course.objects.filter(is_active=True)},
            )

        if not exam_cleared or not job_title or not consent_obtained:
            messages.error(request, "Exam cleared, job title, and publicity consent are required.")
        else:
            obj = existing or Alumni(student=student)
            obj.student = student
            obj.student_name = student.full_name
            obj.phone_number = student.mobile
            obj.email = request.user.email
            obj.course = Course.objects.filter(pk=course_id).first() if course_id else None
            obj.batch_label = batch_label
            obj.passing_year = passing_year
            obj.exam_cleared = exam_cleared
            obj.job_title = job_title
            obj.organization = organization
            obj.job_category = job_category
            obj.rank_or_roll = rank_or_roll
            obj.testimonial_quote = testimonial_quote
            obj.consent_obtained = consent_obtained
            obj.submitted_by = request.user
            # Require Admin review before public showcase
            obj.is_verified = False
            obj.is_published = False
            if "photo" in request.FILES:
                obj.photo = request.FILES["photo"]
            if "poster_image" in request.FILES:
                obj.poster_image = request.FILES["poster_image"]
            try:
                obj.full_clean()
                obj.save()
                messages.success(
                    request,
                    "Your Alumni & placement details have been submitted for Admin verification and homepage publishing.",
                )
                return redirect("students:alumni_submit")
            except Exception as exc:
                messages.error(request, f"Could not save alumni submission: {exc}")

    return render(
        request,
        "students/alumni_submit.html",
        {
            "student": student,
            "existing_alumni": existing,
            "form_data": form_data,
            "courses": Course.objects.filter(is_active=True),
        },
    )


def _admission_fee_for_course(course: Course, site: SiteSetting):
    """Return the Admin-decided Admission Fee first, falling back to Course fee if Admission Fee is 0."""
    from decimal import Decimal

    if site.default_admission_fee is not None and site.default_admission_fee > Decimal("0.00"):
        return site.default_admission_fee
    if course.fee is not None and course.fee > Decimal("0.00"):
        return course.fee
    return Decimal("0.00")


def _monthly_fee_for_course(course: Course, site: SiteSetting):
    """Return the Admin-decided Monthly Tuition Fee first, falling back to Course fee if Monthly Fee is 0."""
    from decimal import Decimal

    if site.default_monthly_fee is not None and site.default_monthly_fee > Decimal("0.00"):
        return site.default_monthly_fee
    if course.fee is not None and course.fee > Decimal("0.00"):
        return course.fee
    return Decimal("0.00")


def _default_next_billing_month(student: StudentProfile, course: Course) -> tuple[int, int]:
    """Return the earliest pending/unpaid billing month for a student and course, or the next month after paid ones."""
    today = timezone.localdate()
    pending = (
        MonthlyFeeSchedule.objects.filter(
            student=student,
            course=course,
            status__in=[MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL],
        )
        .order_by("billing_year", "billing_month")
        .first()
    )
    if pending:
        return pending.billing_year, pending.billing_month
    latest_paid = (
        MonthlyFeeSchedule.objects.filter(student=student, course=course)
        .order_by("-billing_year", "-billing_month")
        .first()
    )
    if latest_paid:
        if latest_paid.billing_month == 12:
            return latest_paid.billing_year + 1, 1
        return latest_paid.billing_year, latest_paid.billing_month + 1
    return today.year, today.month


def _calculate_months_due(
    student: StudentProfile,
    course: Course,
    start_year: int,
    start_month: int,
    months_count: int,
    monthly_fee,
):
    from decimal import Decimal

    total = Decimal("0.00")
    existing_map = {
        (m.billing_year, m.billing_month): m
        for m in MonthlyFeeSchedule.objects.filter(student=student, course=course)
    }
    for y, m in iter_billing_months(start_year, start_month, months_count):
        entry = existing_map.get((y, m))
        if entry:
            if entry.status in {MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL}:
                total += entry.pending_amount
        else:
            total += monthly_fee
    return total


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["GET", "POST"])
def student_course_purchase_view(request):
    """Allow students to purchase courses online from home, or book an Institute Desk visit when not paying online."""
    from decimal import Decimal
    from django.db import transaction

    student = _get_student_or_403(request)
    site = SiteSetting.get_solo()
    online_methods = get_enabled_payment_methods(site, online_only=True, include_razorpay=False)
    online_method_values = {val for val, _ in online_methods}

    if request.method == "POST":
        course_id = request.POST.get("course_id")
        purchase_mode = (request.POST.get("purchase_mode") or "").strip().lower()
        batch_id = (request.POST.get("batch_id") or "").strip()
        payment_method = (request.POST.get("payment_method") or "").strip()
        payment_reference = (request.POST.get("payment_reference") or "").strip()

        course = get_object_or_404(Course, pk=course_id, is_published=True, is_active=True)
        existing_enr = Enrolment.objects.filter(student=student, course=course).first()
        if existing_enr and existing_enr.status in {Enrolment.Status.ACTIVE, Enrolment.Status.COMPLETED}:
            messages.info(request, f"You are already enrolled in '{course.title}'.")
            return redirect("students:purchase_courses")

        selected_batch = None
        if batch_id:
            selected_batch = Batch.objects.filter(
                pk=batch_id,
                course=course,
                is_active=True,
                is_archived=False,
            ).first()
            if not selected_batch:
                messages.error(request, "Selected batch is invalid or no longer open for enrolment.")
                return redirect("students:purchase_courses")

        fee = _admission_fee_for_course(course, site)

        if purchase_mode == "online":
            if fee <= Decimal("0.00"):
                messages.error(
                    request,
                    f"Online payment fee is not set for '{course.title}'. Please visit our Institute Desk to purchase this course.",
                )
                return redirect("students:purchase_courses")
            if payment_method not in online_method_values:
                messages.error(
                    request,
                    "Selected online payment option is disabled or unavailable right now.",
                )
                return redirect("students:purchase_courses")
            if len(payment_reference) < 4:
                messages.error(
                    request,
                    "Online purchase requires a valid Transaction / UTR Reference ID (minimum 4 characters).",
                )
                return redirect("students:purchase_courses")

            with transaction.atomic():
                if existing_enr:
                    enr = existing_enr
                    if selected_batch:
                        enr.batch = selected_batch
                    enr.status = Enrolment.Status.PENDING
                    enr.notes = (
                        f"Online UPI payment submitted (Ref: {payment_reference}). "
                        "Awaiting institute verification within 1-2 working days before activation."
                    )
                    enr.save(update_fields=["batch", "status", "notes", "updated_at"])
                else:
                    enr = Enrolment.objects.create(
                        student=student,
                        course=course,
                        batch=selected_batch,
                        status=Enrolment.Status.PENDING,
                        notes=(
                            f"Online UPI payment submitted (Ref: {payment_reference}). "
                            "Awaiting institute verification within 1-2 working days before activation."
                        ),
                    )

                if not student.course_interest_id:
                    student.course_interest = course
                    student.save(update_fields=["course_interest", "updated_at"])

                pending_pr = PaymentRecord.objects.filter(
                    student=student,
                    course=course,
                    status=PaymentRecord.Status.PENDING,
                ).first()
                if pending_pr:
                    pending_pr.enrolment = enr
                    pending_pr.total_fee = fee
                    pending_pr.amount_paid = Decimal("0.00")
                    pending_pr.payment_date = timezone.localdate()
                    pending_pr.payment_method = payment_method
                    pending_pr.payment_reference = payment_reference
                    pending_pr.coverage_label = f"Online UPI Pending Verification - {course.title}"
                    pending_pr.status = PaymentRecord.Status.PENDING
                    pending_pr.notes = (
                        f"Student submitted UTR/Ref '{payment_reference}' from home. "
                        "Verify bank/UPI credit within 1-2 working days before activating enrolment."
                    )
                    pending_pr.recorded_by = request.user
                    pending_pr.save()
                    pr = pending_pr
                else:
                    pr = PaymentRecord.objects.create(
                        student=student,
                        enrolment=enr,
                        course=course,
                        payment_plan=PaymentRecord.PaymentPlan.COURSE_LUMPSUM,
                        coverage_label=f"Online UPI Pending Verification - {course.title}",
                        total_fee=fee,
                        amount_paid=Decimal("0.00"),
                        payment_date=timezone.localdate(),
                        payment_method=payment_method,
                        payment_reference=payment_reference,
                        status=PaymentRecord.Status.PENDING,
                        notes=(
                            f"Student submitted UTR/Ref '{payment_reference}' from home. "
                            "Verify bank/UPI credit within 1-2 working days before activating enrolment."
                        ),
                        recorded_by=request.user,
                    )

                AuditLog.record(
                    request,
                    "COURSE_PURCHASE_PENDING_VERIFICATION",
                    f"Student {student.student_code} submitted online UPI ref '{payment_reference}' for '{course.title}' (INR {fee}); pending 1-2 day verification.",
                    "PaymentRecord",
                    pr.id,
                )

            messages.info(
                request,
                f"Payment reference ({payment_reference}) received for '{course.title}'! "
                "Our institute will verify your transaction within 1–2 working days (24–48 hours) and activate your course enrolment once confirmed.",
            )
            return redirect("students:purchase_courses")

        if purchase_mode == "desk":
            with transaction.atomic():
                if existing_enr:
                    enr = existing_enr
                    if selected_batch:
                        enr.batch = selected_batch
                    enr.status = Enrolment.Status.PENDING
                    enr.notes = "Desk purchase requested — student must visit Institute Desk to complete payment."
                    enr.save(update_fields=["batch", "status", "notes", "updated_at"])
                else:
                    enr = Enrolment.objects.create(
                        student=student,
                        course=course,
                        batch=selected_batch,
                        status=Enrolment.Status.PENDING,
                        notes="Desk purchase requested — student must visit Institute Desk to complete payment.",
                    )

                if not student.course_interest_id:
                    student.course_interest = course
                    student.save(update_fields=["course_interest", "updated_at"])

                if not PaymentRecord.objects.filter(
                    student=student,
                    course=course,
                    status=PaymentRecord.Status.PENDING,
                ).exists():
                    PaymentRecord.objects.create(
                        student=student,
                        enrolment=enr,
                        course=course,
                        payment_plan=PaymentRecord.PaymentPlan.COURSE_LUMPSUM,
                        coverage_label=f"Institute Desk Purchase Pending - {course.title}",
                        total_fee=fee,
                        amount_paid=Decimal("0.00"),
                        payment_date=timezone.localdate(),
                        payment_method=PaymentRecord.Method.CASH,
                        status=PaymentRecord.Status.PENDING,
                        notes="Offline / without online payment — student must pay at Institute Desk to activate.",
                        recorded_by=request.user,
                    )

                AuditLog.record(
                    request,
                    "COURSE_DESK_PURCHASE_REQUESTED",
                    f"Student {student.student_code} requested desk purchase for '{course.title}' (must visit Institute Desk).",
                    "Enrolment",
                    enr.id,
                )

            messages.warning(
                request,
                f"Without online payment, '{course.title}' cannot be activated from home. Please visit our Institute Desk ({site.location_label}) to complete payment and activate your course.",
            )
            return redirect("students:purchase_courses")

        messages.error(request, "Please select either Online Payment (from home) or Institute Desk Visit.")
        return redirect("students:purchase_courses")

    courses = list(
        Course.objects.filter(is_published=True, is_active=True)
        .select_related("category")
        .prefetch_related("batches")
        .order_by("-is_featured", "title")
    )
    enrolments_by_course = {
        e.course_id: e for e in Enrolment.objects.filter(student=student).select_related("batch")
    }
    pending_payments_by_course = {
        p.course_id: p
        for p in PaymentRecord.objects.filter(
            student=student,
            course__isnull=False,
            status=PaymentRecord.Status.PENDING,
        ).order_by("created_at")
    }
    monthly_fee_default = site.default_monthly_fee or Decimal("0.00")
    course_cards = []
    for c in courses:
        enr = enrolments_by_course.get(c.id)
        pending_pr = pending_payments_by_course.get(c.id)
        active_batches = [b for b in c.batches.all() if b.is_active and not b.is_archived]
        fee = _admission_fee_for_course(c, site)
        course_monthly_fee = _monthly_fee_for_course(c, site)
        is_enrolled = bool(enr and enr.status in {Enrolment.Status.ACTIVE, Enrolment.Status.COMPLETED})
        is_online_pending = bool(
            not is_enrolled and pending_pr and pending_pr.payment_reference
        )
        is_desk_pending = bool(
            not is_enrolled and not is_online_pending and enr and enr.status == Enrolment.Status.PENDING
        )
        course_cards.append(
            {
                "course": c,
                "fee": fee,
                "monthly_fee": course_monthly_fee,
                "batches": active_batches,
                "enrolment": enr,
                "pending_payment": pending_pr,
                "is_enrolled": is_enrolled,
                "is_online_pending": is_online_pending,
                "is_desk_pending": is_desk_pending,
            }
        )

    return render(
        request,
        "students/purchase_courses.html",
        {
            "student": student,
            "course_cards": course_cards,
            "online_methods": online_methods,
            "institute_location": site.location_label,
            "institute_phone": site.contact_phone,
            "default_admission_fee": site.default_admission_fee,
            "default_monthly_fee": monthly_fee_default,
            "razorpay_active": is_razorpay_active(),
            "razorpay_live_mode": has_live_razorpay_keys(),
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def student_razorpay_admission_order_view(request):
    """Create a Razorpay order for first-time Admission Fee decided by Admin."""
    from decimal import Decimal

    if not is_razorpay_active():
        return JsonResponse({"error": "Razorpay online payment is currently disabled."}, status=503)

    student = _get_student_or_403(request)
    site = SiteSetting.get_solo()
    course_id = request.POST.get("course_id")
    batch_id = (request.POST.get("batch_id") or "").strip()

    course = get_object_or_404(Course, pk=course_id, is_published=True, is_active=True)
    existing_enr = Enrolment.objects.filter(student=student, course=course).first()
    if existing_enr and existing_enr.status in {Enrolment.Status.ACTIVE, Enrolment.Status.COMPLETED}:
        return JsonResponse({"error": f"You are already enrolled in '{course.title}'."}, status=400)

    selected_batch = None
    if batch_id:
        selected_batch = Batch.objects.filter(pk=batch_id, course=course, is_active=True, is_archived=False).first()
        if not selected_batch:
            return JsonResponse({"error": "Selected batch is invalid or closed."}, status=400)

    admission_fee = _admission_fee_for_course(course, site)
    if admission_fee <= Decimal("0.00"):
        return JsonResponse(
            {"error": "Admission fee has not been set by Admin yet. Please visit the Institute Desk."},
            status=400,
        )

    try:
        order = create_razorpay_order(
            admission_fee,
            receipt=f"ADM-{student.id}-{course.id}",
            notes={"student_code": student.student_code, "course_id": str(course.id)},
        )
    except Exception as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    orders = dict(request.session.get("_razorpay_orders") or {})
    orders[order["order_id"]] = {
        "flow": "admission",
        "student_id": student.id,
        "course_id": course.id,
        "batch_id": selected_batch.id if selected_batch else None,
        "admission_fee": str(admission_fee),
        "total_amount": str(admission_fee),
    }
    request.session["_razorpay_orders"] = orders
    request.session.modified = True

    payload = {
        "mode": order["mode"],
        "key_id": order["key_id"],
        "order_id": order["order_id"],
        "amount": order["amount"],
        "amount_inr": str(admission_fee),
        "currency": "INR",
        "course_title": course.title,
        "description": f"One-Time Admission Fee (INR {admission_fee})",
        "prefill": {
            "name": student.full_name,
            "email": request.user.email,
            "contact": student.mobile,
        },
    }
    if order["mode"] == "sandbox":
        payload["sandbox_payment_id"] = order["sandbox_payment_id"]
        payload["sandbox_signature"] = order["sandbox_signature"]
    return JsonResponse(payload)


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def student_razorpay_due_order_view(request):
    """Create a Razorpay order to clear one specific generated monthly due (MonthlyFeeSchedule)."""
    from decimal import Decimal

    if not is_razorpay_active():
        return JsonResponse({"error": "Razorpay online payment is currently disabled."}, status=503)

    student = _get_student_or_403(request)
    schedule_id = request.POST.get("schedule_id")
    schedule = get_object_or_404(
        MonthlyFeeSchedule.objects.select_related("course"),
        pk=schedule_id,
        student=student,
    )
    if schedule.status not in {MonthlyFeeSchedule.Status.PENDING, MonthlyFeeSchedule.Status.PARTIAL}:
        return JsonResponse({"error": f"The bill for {schedule.month_label} is already cleared."}, status=400)
    due_amount = schedule.pending_amount
    if due_amount <= Decimal("0.00"):
        return JsonResponse({"error": "No pending balance remains on this bill."}, status=400)

    try:
        order = create_razorpay_order(
            due_amount,
            receipt=f"DUE-{schedule.id}-{student.id}",
            notes={"student_code": student.student_code, "schedule_id": str(schedule.id)},
        )
    except Exception as exc:
        return JsonResponse({"error": str(exc)}, status=502)

    orders = dict(request.session.get("_razorpay_orders") or {})
    orders[order["order_id"]] = {
        "flow": "generated_due",
        "student_id": student.id,
        "course_id": schedule.course_id,
        "schedule_id": schedule.id,
        "total_amount": str(due_amount),
    }
    request.session["_razorpay_orders"] = orders
    request.session.modified = True

    payload = {
        "mode": order["mode"],
        "key_id": order["key_id"],
        "order_id": order["order_id"],
        "amount": order["amount"],
        "amount_inr": str(due_amount),
        "currency": "INR",
        "course_title": schedule.course.title,
        "description": f"Generated Bill - {schedule.month_label} (INR {due_amount})",
        "prefill": {
            "name": student.full_name,
            "email": request.user.email,
            "contact": student.mobile,
        },
    }
    if order["mode"] == "sandbox":
        payload["sandbox_payment_id"] = order["sandbox_payment_id"]
        payload["sandbox_signature"] = order["sandbox_signature"]
    return JsonResponse(payload)


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def student_razorpay_callback_view(request):
    """Verify Razorpay payment signature and activate Admission or clear one Generated Due atomically."""
    from decimal import Decimal
    from django.db import transaction

    if not is_razorpay_active():
        return JsonResponse(
            {"error": "Razorpay online gateway is currently disabled."},
            status=503,
        )

    student = _get_student_or_403(request)
    order_id = (request.POST.get("razorpay_order_id") or "").strip()
    payment_id = (request.POST.get("razorpay_payment_id") or "").strip()
    signature = (request.POST.get("razorpay_signature") or "").strip()
    if not verify_razorpay_signature(order_id, payment_id, signature):
        return JsonResponse({"error": "Invalid Razorpay payment signature."}, status=400)

    orders = dict(request.session.get("_razorpay_orders") or {})
    order_data = orders.get(order_id)
    if not order_data or order_data.get("student_id") != student.id:
        return JsonResponse({"error": "Razorpay order session is invalid or already processed."}, status=400)

    if PaymentRecord.objects.filter(payment_reference=payment_id, status=PaymentRecord.Status.PAID).exists():
        return JsonResponse({"error": "Payment reference has already been processed."}, status=400)

    course = get_object_or_404(Course, pk=order_data["course_id"], is_active=True)
    live_meta = fetch_razorpay_payment(payment_id) or {}
    meta_method = (live_meta.get("method") or "").strip()
    meta_detail = (live_meta.get("vpa") or live_meta.get("bank") or "").strip()
    meta_note = f" [{meta_method}{': ' + meta_detail if meta_detail else ''}]" if meta_method else ""

    with transaction.atomic():
        orders.pop(order_id, None)
        request.session["_razorpay_orders"] = orders
        request.session.modified = True

        if order_data["flow"] == "admission":
            batch_obj = (
                Batch.objects.filter(pk=order_data.get("batch_id"), course=course, is_active=True, is_archived=False).first()
                if order_data.get("batch_id")
                else None
            )
            enr = Enrolment.objects.filter(student=student, course=course).first()
            if enr:
                if batch_obj:
                    enr.batch = batch_obj
                enr.status = Enrolment.Status.ACTIVE
                enr.notes = f"Admitted online via Razorpay ({payment_id})."
                enr.save(update_fields=["batch", "status", "notes", "updated_at"])
            else:
                enr = Enrolment.objects.create(
                    student=student,
                    course=course,
                    batch=batch_obj,
                    status=Enrolment.Status.ACTIVE,
                    notes=f"Admitted online via Razorpay ({payment_id}).",
                )

            if not student.course_interest_id:
                student.course_interest = course
                student.save(update_fields=["course_interest", "updated_at"])

            admission_fee = Decimal(order_data["admission_fee"])
            pending_pr = PaymentRecord.objects.filter(
                student=student,
                course=course,
                status=PaymentRecord.Status.PENDING,
            ).first()
            if pending_pr:
                pending_pr.enrolment = enr
                pending_pr.payment_plan = PaymentRecord.PaymentPlan.ADMISSION_FEE
                pending_pr.coverage_label = f"One-Time Admission Fee ({course.title})"
                pending_pr.total_fee = admission_fee
                pending_pr.amount_paid = admission_fee
                pending_pr.payment_date = timezone.localdate()
                pending_pr.payment_method = PaymentRecord.Method.RAZORPAY
                pending_pr.payment_reference = payment_id
                pending_pr.status = PaymentRecord.Status.PAID
                pending_pr.notes = f"Paid online via Razorpay (Order: {order_id}){meta_note}."
                pending_pr.recorded_by = request.user
                pending_pr.save()
                adm_pr = pending_pr
            else:
                adm_pr = PaymentRecord.objects.create(
                    student=student,
                    enrolment=enr,
                    course=course,
                    payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE,
                    coverage_label=f"One-Time Admission Fee ({course.title})",
                    total_fee=admission_fee,
                    amount_paid=admission_fee,
                    payment_date=timezone.localdate(),
                    payment_method=PaymentRecord.Method.RAZORPAY,
                    payment_reference=payment_id,
                    status=PaymentRecord.Status.PAID,
                    notes=f"Paid online via Razorpay (Order: {order_id}){meta_note}.",
                    recorded_by=request.user,
                )

            AuditLog.record(
                request,
                "COURSE_PURCHASED_RAZORPAY",
                f"Student {student.student_code} paid Admission Fee INR {admission_fee} via Razorpay ({payment_id}) for '{course.title}'.",
                "Enrolment",
                enr.id,
            )
            notify_admins_razorpay_payment(adm_pr)
            messages.success(
                request,
                f"Razorpay payment confirmed! Your admission to '{course.title}' is now active (Receipt #{adm_pr.receipt_number}).",
            )
            return JsonResponse(
                {
                    "status": "verified",
                    "payment_id": payment_id,
                    "receipt_number": adm_pr.receipt_number,
                    "redirect_url": reverse("students:courses"),
                }
            )

        if order_data["flow"] == "generated_due":
            schedule = get_object_or_404(
                MonthlyFeeSchedule.objects.select_related("course"),
                pk=order_data["schedule_id"],
                student=student,
            )
            try:
                pr = clear_single_generated_due(
                    schedule=schedule,
                    payment_method=PaymentRecord.Method.RAZORPAY,
                    payment_reference=payment_id,
                    notes=f"Cleared generated bill via Razorpay (Order: {order_id}){meta_note}.",
                    recorded_by=request.user,
                )
            except ValueError as exc:
                return JsonResponse({"error": str(exc)}, status=400)

            AuditLog.record(
                request,
                "GENERATED_BILL_CLEARED_RAZORPAY",
                f"Student {student.student_code} cleared generated bill {schedule.month_label} (INR {pr.amount_paid}) via Razorpay ({payment_id}).",
                "PaymentRecord",
                pr.id,
            )
            notify_admins_razorpay_payment(pr)
            messages.success(
                request,
                f"Generated bill for {schedule.month_label} cleared via Razorpay (Receipt #{pr.receipt_number}).",
            )
            return JsonResponse(
                {
                    "status": "verified",
                    "payment_id": payment_id,
                    "receipt_number": pr.receipt_number,
                    "redirect_url": reverse("students:payments"),
                }
            )

    return JsonResponse({"error": "Unsupported Razorpay order flow."}, status=400)
