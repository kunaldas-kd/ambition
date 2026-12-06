"""Batch, class session timetable, and attendance models for AMBITION."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel
from courses.models import Course


class Batch(TimeStampedModel):
    """Scheduled coaching batch for a specific course."""

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="batches")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=40, unique=True)
    faculty = models.ManyToManyField(
        "faculty.FacultyProfile",
        blank=True,
        related_name="batches",
    )
    timing_label = models.CharField(max_length=120, help_text="e.g., Mon-Sat, 08:00 AM - 10:00 AM")
    learning_mode = models.CharField(
        max_length=20,
        choices=Course.LearningMode.choices,
        default=Course.LearningMode.OFFLINE,
    )
    classroom_or_link = models.CharField(
        max_length=255,
        blank=True,
        help_text="Classroom number/hall or online meeting URL/platform details.",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_archived = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-start_date", "name"]
        verbose_name_plural = "Batches"

    def __str__(self) -> str:
        return f"{self.name} ({self.course.title})"


class ClassSession(TimeStampedModel):
    """Individual scheduled class session inside a batch timetable."""

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        RESCHEDULED = "rescheduled", "Rescheduled"

    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="class_sessions")
    subject = models.ForeignKey(
        "courses.Subject",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="class_sessions",
    )
    faculty = models.ForeignKey(
        "faculty.FacultyProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="class_sessions",
    )
    topic = models.CharField(max_length=220)
    session_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    mode = models.CharField(
        max_length=20,
        choices=Course.LearningMode.choices,
        default=Course.LearningMode.OFFLINE,
    )
    location_or_meeting = models.CharField(max_length=255)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
        db_index=True,
    )

    class Meta:
        ordering = ["session_date", "start_time"]
        indexes = [
            models.Index(fields=["session_date", "status"]),
            models.Index(fields=["batch", "session_date"]),
        ]

    @property
    def subject_display(self) -> str:
        return self.subject.name if self.subject_id else self.batch.course.title

    @property
    def time_range_display(self) -> str:
        return f"{self.start_time.strftime('%I:%M %p')} - {self.end_time.strftime('%I:%M %p')}"

    def __str__(self) -> str:
        return f"{self.batch.name} | {self.subject_display}: {self.topic} ({self.session_date})"


class StudentAttendance(TimeStampedModel):
    """Per-date, per-batch attendance register entry for an enrolled student."""

    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        EXCUSED = "excused", "Excused / Leave"

    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="attendances")
    student = models.ForeignKey("students.StudentProfile", on_delete=models.CASCADE, related_name="attendances")
    session = models.ForeignKey(
        ClassSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="attendances",
    )
    attendance_date = models.DateField(default=timezone.localdate, db_index=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PRESENT,
        db_index=True,
    )
    remarks = models.CharField(max_length=200, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marked_attendances",
    )

    class Meta:
        ordering = ["-attendance_date", "student__full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["batch", "student", "attendance_date"],
                name="unique_batch_student_attendance_date",
            )
        ]
        indexes = [
            models.Index(fields=["attendance_date", "batch"]),
            models.Index(fields=["student", "attendance_date"]),
        ]

    def __str__(self) -> str:
        return f"{self.attendance_date} | {self.student.full_name} ({self.batch.code}) - {self.get_status_display()}"
