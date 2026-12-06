"""Student portal views (strictly isolated to the logged-in student's own records)."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from academics.models import ClassSession, StudentAttendance
from academics.services import summarize_student_attendance
from accounts.models import User
from assessments.models import TestAttempt
from assessments.services import student_eligible_tests_queryset
from core.permissions import role_required
from core.validators import normalize_indian_mobile
from courses.models import Course, StudentTopicProgress, SyllabusChapter, SyllabusTopic, SyllabusVersion
from courses.syllabus_ai import build_syllabus_visualization
from marketing.models import CommunicationConsent
from materials.models import Material
from notices.models import Notice
from notifications.models import NotificationLog, NotificationPreference
from payments.models import MonthlyFeeSchedule, PaymentRecord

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
        },
    )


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
