"""Admission enquiry models with server-side validation and lead workflow."""
from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from courses.models import Course


class Enquiry(TimeStampedModel):
    """Admission / counselling enquiry submitted from the public website or admin desk."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        INTERESTED = "interested", "Interested"
        ADMITTED = "admitted", "Admitted"
        CLOSED = "closed", "Closed"

    student_name = models.CharField(max_length=150)
    mobile_number = models.CharField(max_length=15, db_index=True)
    email = models.EmailField(blank=True)
    interested_exam = models.CharField(max_length=150)
    preferred_course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enquiries",
    )
    preferred_course_text = models.CharField(max_length=150, blank=True)
    learning_mode = models.CharField(
        max_length=20,
        choices=Course.LearningMode.choices,
        default=Course.LearningMode.HYBRID,
    )
    message = models.TextField(max_length=1000, blank=True)
    consent_given = models.BooleanField(default=False)
    consent_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
        db_index=True,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_enquiries",
    )
    internal_notes = models.TextField(blank=True)
    converted_student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="source_enquiries",
    )
    source_channel = models.CharField(max_length=40, default="web_form")

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Enquiries"
        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]

    @property
    def course_display(self) -> str:
        if self.preferred_course:
            return self.preferred_course.title
        return self.preferred_course_text or "Not sure yet"

    def __str__(self) -> str:
        return f"{self.student_name} ({self.interested_exam}) - {self.get_status_display()}"
