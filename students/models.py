"""Student profile and course/batch enrolment models."""
import uuid

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from core.validators import validate_image_file


class StudentProfile(TimeStampedModel):
    """Student record with minimal personal information and contact preferences."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    student_code = models.CharField(max_length=32, unique=True, blank=True)
    full_name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=15, db_index=True)
    profile_photo = models.ImageField(
        upload_to="students/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    address = models.TextField(blank=True)
    education_info = models.CharField(max_length=255, blank=True)
    course_interest = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="interested_students",
    )
    privacy_acknowledged_at = models.DateTimeField(null=True, blank=True)
    is_alumni = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True once Admin registers this student as a passed-out / placed Alumni.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.student_code:
            self.student_code = f"AMB-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.full_name} ({self.student_code})"


class Enrolment(TimeStampedModel):
    """Enrolment linking a student to a course and optionally an active batch."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        SUSPENDED = "suspended", "Suspended"
        CANCELLED = "cancelled", "Cancelled"

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.CASCADE,
        related_name="enrolments",
    )
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.PROTECT,
        related_name="enrolments",
    )
    batch = models.ForeignKey(
        "academics.Batch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrolments",
    )
    enrolled_at = models.DateField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-enrolled_at", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["student", "course"], name="uniq_student_course_enrolment"),
        ]
        indexes = [
            models.Index(fields=["batch", "status"]),
        ]

    def __str__(self) -> str:
        batch_label = self.batch.name if self.batch else "Unassigned Batch"
        return f"{self.student.full_name} -> {self.course.title} [{batch_label}]"
