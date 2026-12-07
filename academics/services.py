"""Shared attendance recording and summary helpers for Admin and Faculty portals."""
from datetime import date

from django.db import transaction

from students.models import Enrolment

from .models import Batch, ClassSession, StudentAttendance


def save_batch_attendance(
    *,
    batch: Batch,
    attendance_date: date,
    post_data,
    marked_by,
    session: ClassSession | None = None,
) -> int:
    """Persist per-student attendance status for all active students in a batch on a given date."""
    enrolments = Enrolment.objects.filter(
        batch=batch,
        status=Enrolment.Status.ACTIVE,
        student__is_active=True,
    ).select_related("student")
    valid_statuses = set(dict(StudentAttendance.Status.choices))
    use_checkboxes = str(post_data.get("attendance_mode") or "").strip() == "checkbox"
    saved_count = 0

    with transaction.atomic():
        for enr in enrolments:
            sid = enr.student_id
            if use_checkboxes and f"status_{sid}" not in post_data:
                status_val = (
                    StudentAttendance.Status.PRESENT
                    if post_data.get(f"present_{sid}")
                    else StudentAttendance.Status.ABSENT
                )
            else:
                status_val = (post_data.get(f"status_{sid}") or "").strip()
                if status_val not in valid_statuses:
                    continue
            remarks_val = (post_data.get(f"remarks_{enr.student_id}") or "").strip()[:200]
            defaults = {
                "status": status_val,
                "remarks": remarks_val,
                "marked_by": marked_by,
            }
            if session is not None:
                defaults["session"] = session
            StudentAttendance.objects.update_or_create(
                batch=batch,
                student=enr.student,
                attendance_date=attendance_date,
                defaults=defaults,
            )
            saved_count += 1

    return saved_count


def summarize_student_attendance(queryset) -> dict:
    """Compute attendance counts and percentage for a queryset of StudentAttendance rows."""
    records = list(queryset)
    total = len(records)
    present = sum(1 for r in records if r.status == StudentAttendance.Status.PRESENT)
    late = sum(1 for r in records if r.status == StudentAttendance.Status.LATE)
    absent = sum(1 for r in records if r.status == StudentAttendance.Status.ABSENT)
    excused = sum(1 for r in records if r.status == StudentAttendance.Status.EXCUSED)
    attended = present + late
    effective_total = present + late + absent
    percent = round((attended / effective_total) * 100, 1) if effective_total > 0 else 0.0
    return {
        "total": total,
        "present": present,
        "late": late,
        "absent": absent,
        "excused": excused,
        "attended": attended,
        "percent": percent,
    }
