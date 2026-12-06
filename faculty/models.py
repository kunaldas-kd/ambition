"""Faculty profile models with verification and publication controls."""
from django.conf import settings
from django.db import models

from core.models import TimeStampedModel
from core.validators import validate_image_file


class FacultyProfile(TimeStampedModel):
    """Faculty / teacher profile linked optionally to a FACULTY or ADMIN user account."""

    class AccessOption(models.TextChoices):
        ADMINISTRATION = "administration", "Administration / Admin"
        STAFF_FACULTY = "staff_faculty", "Staffs / Faculty"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="faculty_profile",
    )
    access_option = models.CharField(
        max_length=24,
        choices=AccessOption.choices,
        default=AccessOption.STAFF_FACULTY,
        db_index=True,
        help_text="Select 1 for Administration / Admin access, or 2 for Staffs / Faculty access.",
    )
    name = models.CharField(max_length=150)
    subject = models.CharField(max_length=150)
    qualification = models.CharField(max_length=200)
    experience_summary = models.CharField(max_length=120, blank=True)
    biography = models.TextField(blank=True)
    photo = models.ImageField(
        upload_to="faculty/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    courses = models.ManyToManyField(
        "courses.Course",
        blank=True,
        related_name="faculty_members",
    )
    is_verified = models.BooleanField(
        default=False,
        help_text="Only publish real faculty details after verification and consent.",
    )
    is_published = models.BooleanField(default=False, db_index=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.subject})"
