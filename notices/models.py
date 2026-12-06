"""Exam notices and current affairs models."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from core.models import TimeStampedModel
from core.validators import validate_pdf_file


class Notice(TimeStampedModel):
    """Official examination update / recruitment notice with source URL and verification flag."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=220)
    exam_name = models.CharField(max_length=150)
    category = models.ForeignKey(
        "courses.Category",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notices",
    )
    description = models.TextField()
    issuing_authority = models.CharField(max_length=180)
    official_url = models.URLField(blank=True)
    notice_date = models.DateField(default=timezone.localdate, db_index=True)
    deadline = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    is_published = models.BooleanField(default=False, db_index=True)
    is_verified = models.BooleanField(
        default=False,
        help_text="Only mark verified after confirming the official source URL.",
    )
    is_demo = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_notices",
    )

    class Meta:
        ordering = ["-notice_date", "-created_at"]
        indexes = [
            models.Index(fields=["status", "is_published", "notice_date"]),
        ]

    @property
    def is_expired_by_date(self) -> bool:
        return bool(self.deadline and self.deadline < timezone.localdate())

    def __str__(self) -> str:
        return f"{self.exam_name}: {self.title}"


class CurrentAffairsArticle(TimeStampedModel):
    """Current affairs daily updates, monthly compilations, and subject notes."""

    class UpdateType(models.TextChoices):
        DAILY = "daily", "Daily Update"
        MONTHLY = "monthly", "Monthly Compilation"
        SUBJECT_NOTE = "subject_note", "Subject Digest"

    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=240, unique=True)
    update_type = models.CharField(
        max_length=20,
        choices=UpdateType.choices,
        default=UpdateType.DAILY,
        db_index=True,
    )
    subject_category = models.CharField(max_length=100, default="National & International")
    summary = models.TextField()
    content = models.TextField()
    published_date = models.DateField(default=timezone.localdate, db_index=True)
    pdf_resource = models.FileField(
        upload_to="current_affairs/",
        blank=True,
        null=True,
        validators=[validate_pdf_file],
    )
    is_published = models.BooleanField(default=True, db_index=True)
    is_demo = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="current_affairs_articles",
    )

    class Meta:
        ordering = ["-published_date", "-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:200] or f"update-{uuid.uuid4().hex[:6]}"
            slug = base
            idx = 1
            while CurrentAffairsArticle.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{idx}"
                idx += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.title
