"""Verified public student results (published only with verification and consent)."""
from django.db import models

from core.models import TimeStampedModel
from core.validators import validate_image_file


class PublishedResult(TimeStampedModel):
    """Public achiever showcase record requiring explicit verification and consent."""

    student_name = models.CharField(max_length=150)
    exam_name = models.CharField(max_length=150)
    rank_or_score = models.CharField(max_length=100)
    year = models.PositiveIntegerField()
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_results",
    )
    photo = models.ImageField(
        upload_to="results/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    remarks = models.CharField(max_length=255, blank=True)
    is_verified = models.BooleanField(default=False)
    consent_obtained = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False, db_index=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-year", "student_name"]

    @property
    def is_eligible_for_public(self) -> bool:
        return self.is_published and self.is_verified and self.consent_obtained

    def __str__(self) -> str:
        return f"{self.student_name} - {self.exam_name} ({self.year})"
