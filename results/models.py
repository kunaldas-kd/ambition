"""Verified public student results and Alumni placement showcase models."""
from django.conf import settings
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


class Alumni(TimeStampedModel):
    """Passed-out and placed student alumni profile with promotional poster/photo and private admin contact record."""

    student = models.OneToOneField(
        "students.StudentProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alumni_record",
    )
    student_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20, blank=True, db_index=True)
    email = models.EmailField(blank=True)
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alumni",
    )
    batch_label = models.CharField(max_length=120, blank=True)
    passing_year = models.PositiveIntegerField(db_index=True)
    exam_cleared = models.CharField(max_length=150)
    job_title = models.CharField(max_length=150, help_text="e.g., Station Master, Tax Assistant, Sub-Inspector")
    organization = models.CharField(max_length=180, blank=True, help_text="e.g., Indian Railways, SSC / CBIC, WB Police")
    job_category = models.CharField(
        max_length=100,
        blank=True,
        db_index=True,
        help_text="e.g., Railways, SSC, Banking, WB State, Defence, Teaching",
    )
    rank_or_roll = models.CharField(max_length=100, blank=True)
    photo = models.ImageField(
        upload_to="alumni/photos/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    poster_image = models.ImageField(
        upload_to="alumni/posters/",
        blank=True,
        null=True,
        validators=[validate_image_file],
        help_text="Promotional poster or congratulatory banner image.",
    )
    testimonial_quote = models.TextField(blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_alumni",
    )
    is_verified = models.BooleanField(default=False)
    consent_obtained = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False, db_index=True)
    is_featured = models.BooleanField(default=False, db_index=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_featured", "-passing_year", "student_name"]
        verbose_name_plural = "Alumni"

    def save(self, *args, **kwargs):
        if not self.job_category and self.exam_cleared:
            self.job_category = self.exam_cleared.split()[0][:100]
        super().save(*args, **kwargs)
        if self.student_id and not self.student.is_alumni:
            self.student.is_alumni = True
            self.student.save(update_fields=["is_alumni", "updated_at"])

    @property
    def display_image(self):
        return self.poster_image or self.photo

    @property
    def job_summary(self) -> str:
        if self.organization:
            return f"{self.job_title} — {self.organization}"
        return self.job_title

    @property
    def is_eligible_for_public(self) -> bool:
        return self.is_published and self.is_verified and self.consent_obtained

    def __str__(self) -> str:
        return f"{self.student_name} ({self.job_title}, {self.passing_year})"
