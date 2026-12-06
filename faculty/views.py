"""Public faculty directory and dedicated Faculty Portal views."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from academics.models import Batch, ClassSession, StudentAttendance
from academics.services import save_batch_attendance
from accounts.models import User
from assessments.models import TestAttempt
from core.permissions import role_required
from core.validators import parse_int_id
from courses.models import Course, Subject
from materials.models import Material
from students.models import Enrolment

from .models import FacultyProfile


def public_faculty_list_view(request):
    faculty_members = FacultyProfile.objects.filter(
        is_published=True, is_verified=True
    ).prefetch_related("courses")
    return render(request, "public/faculty.html", {"faculty_members": faculty_members})


def _get_faculty_profile_or_403(request) -> FacultyProfile:
    profile = getattr(request.user, "faculty_profile", None)
    if not profile and not request.user.is_admin_staff:
        raise PermissionDenied("No faculty profile linked to this account.")
    return profile


@role_required(User.Role.FACULTY)
def faculty_dashboard_view(request):
    profile = _get_faculty_profile_or_403(request)
    if profile:
        batches = Batch.objects.filter(faculty=profile, is_archived=False).select_related("course")
        sessions = ClassSession.objects.filter(batch__in=batches).select_related("batch", "subject").order_by("session_date", "start_time")
    else:
        batches = Batch.objects.filter(is_archived=False).select_related("course")
        sessions = ClassSession.objects.all().select_related("batch", "subject").order_by("session_date", "start_time")

    today = timezone.localdate()
    upcoming_sessions = sessions.filter(session_date__gte=today)[:10]
    batch_ids = list(batches.values_list("id", flat=True))
    student_count = Enrolment.objects.filter(batch_id__in=batch_ids, status=Enrolment.Status.ACTIVE).count()
    if profile:
        course_ids = list(
            Course.objects.filter(Q(faculty_members=profile) | Q(batches__faculty=profile, batches__is_archived=False))
            .values_list("id", flat=True)
            .distinct()
        )
    else:
        course_ids = list(batches.values_list("course_id", flat=True).distinct())
    materials = Material.objects.filter(course_id__in=course_ids, is_active=True)[:8]

    return render(
        request,
        "faculty/dashboard.html",
        {
            "faculty_profile": profile,
            "batches": batches,
            "upcoming_sessions": upcoming_sessions,
            "student_count": student_count,
            "materials": materials,
        },
    )


@role_required(User.Role.FACULTY)
def faculty_batch_detail_view(request, batch_id):
    from datetime import date as dt_date

    profile = _get_faculty_profile_or_403(request)
    batch = get_object_or_404(Batch.objects.select_related("course"), pk=batch_id)
    if profile and not batch.faculty.filter(pk=profile.pk).exists() and not request.user.is_admin_staff:
        raise PermissionDenied("You are not assigned to this batch.")

    raw_att_date = (request.POST.get("attendance_date") or request.GET.get("date") or "").strip()
    try:
        attendance_date = dt_date.fromisoformat(raw_att_date) if raw_att_date else timezone.localdate()
    except ValueError:
        attendance_date = timezone.localdate()

    enrolments = Enrolment.objects.filter(batch=batch, status=Enrolment.Status.ACTIVE).select_related("student", "student__user")
    sessions = ClassSession.objects.filter(batch=batch).select_related("subject", "faculty").order_by("session_date", "start_time")
    subjects = Subject.objects.filter(course=batch.course)

    if request.method == "POST":
        if batch.is_archived:
            messages.error(request, "This batch is archived and cannot be modified.")
            return redirect("faculty:batch_detail", batch_id=batch.id)
        action = request.POST.get("action")
        if action == "mark_attendance":
            count = save_batch_attendance(
                batch=batch,
                attendance_date=attendance_date,
                post_data=request.POST,
                marked_by=request.user,
            )
            messages.success(request, f"Attendance saved for {count} student(s) on {attendance_date.strftime('%d %b %Y')}.")
            return redirect(f"{request.path}?date={attendance_date.isoformat()}") if raw_att_date else redirect("faculty:batch_detail", batch_id=batch.id)
        if action == "add_session":
            from datetime import time as dt_time

            subject_id = parse_int_id(request.POST.get("subject_id"))
            topic = (request.POST.get("topic") or "").strip()
            session_date = (request.POST.get("session_date") or "").strip()
            start_time_raw = (request.POST.get("start_time") or "").strip()
            end_time_raw = (request.POST.get("end_time") or "").strip()
            location = (request.POST.get("location_or_meeting") or batch.classroom_or_link or "Main Classroom").strip()
            notes = (request.POST.get("notes") or "").strip()
            subject = get_object_or_404(Subject, pk=subject_id, course=batch.course) if subject_id else None
            if topic and session_date and start_time_raw and end_time_raw:
                try:
                    parsed_date = dt_date.fromisoformat(session_date)
                    parsed_start = dt_time.fromisoformat(start_time_raw)
                    parsed_end = dt_time.fromisoformat(end_time_raw)
                except ValueError:
                    messages.error(request, "Invalid date or time format.")
                    return redirect(f"{request.path}?date={attendance_date.isoformat()}") if raw_att_date else redirect("faculty:batch_detail", batch_id=batch.id)
                if parsed_end <= parsed_start:
                    messages.error(request, "End time must be after start time.")
                else:
                    try:
                        cs = ClassSession(
                            batch=batch,
                            subject=subject,
                            faculty=profile,
                            topic=topic,
                            session_date=parsed_date,
                            start_time=parsed_start,
                            end_time=parsed_end,
                            mode=batch.learning_mode,
                            location_or_meeting=location,
                            notes=notes,
                        )
                        cs.full_clean()
                        cs.save()
                        messages.success(request, "Class session added to batch schedule.")
                    except Exception as exc:
                        messages.error(request, f"Could not schedule session: {exc}")
            else:
                messages.error(request, "Please fill all required session fields.")
        elif action == "update_session_status":
            sid = parse_int_id(request.POST.get("session_id"))
            session_obj = get_object_or_404(ClassSession, pk=sid, batch=batch)
            new_status = request.POST.get("status")
            if new_status in dict(ClassSession.Status.choices):
                session_obj.status = new_status
                session_obj.notes = (request.POST.get("notes") or session_obj.notes).strip()
                session_obj.save()
                messages.success(request, "Class session updated.")
        return redirect(f"{request.path}?date={attendance_date.isoformat()}") if raw_att_date else redirect("faculty:batch_detail", batch_id=batch.id)

    att_map = {
        a.student_id: a
        for a in StudentAttendance.objects.filter(batch=batch, attendance_date=attendance_date)
    }
    attendance_rows = [
        {
            "student": e.student,
            "status": att_map[e.student_id].status if e.student_id in att_map else StudentAttendance.Status.PRESENT,
            "remarks": att_map[e.student_id].remarks if e.student_id in att_map else "",
        }
        for e in enrolments
    ]

    return render(
        request,
        "faculty/batch_detail.html",
        {
            "faculty_profile": profile,
            "batch": batch,
            "enrolments": enrolments,
            "sessions": sessions,
            "subjects": subjects,
            "attendance_date": attendance_date,
            "attendance_rows": attendance_rows,
            "attendance_status_choices": StudentAttendance.Status.choices,
        },
    )


@role_required(User.Role.FACULTY)
@require_http_methods(["GET", "POST"])
def faculty_resources_view(request):
    profile = _get_faculty_profile_or_403(request)
    batches = Batch.objects.filter(faculty=profile, is_archived=False) if profile else Batch.objects.filter(is_archived=False)
    if profile:
        allowed_courses = Course.objects.filter(
            Q(faculty_members=profile) | Q(batches__faculty=profile, batches__is_archived=False)
        ).distinct()
    else:
        allowed_courses = Course.objects.filter(is_active=True)
    allowed_course_ids = set(allowed_courses.values_list("id", flat=True))

    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()
        description = (request.POST.get("description") or "").strip()
        course_id_raw = request.POST.get("course_id") or ""
        file_obj = request.FILES.get("file")
        try:
            course_id_int = int(course_id_raw)
        except ValueError:
            course_id_int = None

        if title and file_obj and course_id_int:
            if profile and course_id_int not in allowed_course_ids:
                raise PermissionDenied("You can only upload resources for your assigned courses.")
            course_obj = get_object_or_404(Course, pk=course_id_int)
            mat = Material(
                title=title,
                description=description,
                course=course_obj,
                file=file_obj,
                file_type=file_obj.name.rsplit(".", 1)[-1].upper(),
                is_public=bool(request.POST.get("is_public")),
                uploaded_by=request.user,
            )
            try:
                mat.full_clean()
                mat.save()
                messages.success(request, "Study resource uploaded successfully.")
            except Exception as exc:
                messages.error(request, f"Upload failed: {exc}")
        else:
            messages.error(request, "Title, course, and file are required.")
        return redirect("faculty:resources")

    materials = Material.objects.filter(course_id__in=allowed_course_ids, is_active=True).select_related("course")
    # Authorized test performance for assigned batches
    student_ids = Enrolment.objects.filter(batch__in=batches, status=Enrolment.Status.ACTIVE).values_list("student_id", flat=True)
    attempts = TestAttempt.objects.filter(
        student_id__in=student_ids,
        status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
    ).select_related("student", "mock_test")[:20]

    return render(
        request,
        "faculty/resources.html",
        {
            "faculty_profile": profile,
            "courses": allowed_courses,
            "materials": materials,
            "attempts": attempts,
        },
    )
