"""Study material models with upload validation and access control."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel
from core.validators import validate_document_file


class Material(TimeStampedModel):
    """Downloadable study notes, practice sheets, and reference documents."""

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="materials",
    )
    subject = models.ForeignKey(
        "courses.Subject",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="materials",
    )
    category = models.ForeignKey(
        "courses.Category",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="materials",
    )
    file = models.FileField(
        upload_to="materials/",
        blank=True,
        null=True,
        validators=[validate_document_file],
    )
    file_type = models.CharField(max_length=30, default="PDF")
    published_at = models.DateTimeField(default=timezone.now, db_index=True)
    is_public = models.BooleanField(
        default=True,
        db_index=True,
        help_text="If unchecked, only actively enrolled students in the course (or staff/faculty) can download.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_demo = models.BooleanField(default=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_materials",
    )
    download_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [
            models.Index(fields=["is_public", "is_active"]),
        ]

    @property
    def has_file(self) -> bool:
        return bool(self.file and self.file.name)

    def __str__(self) -> str:
        return self.title
