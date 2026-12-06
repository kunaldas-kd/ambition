"""Course, Category, Subject, and Digital Syllabus Management models."""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from core.models import TimeStampedModel
from core.validators import validate_image_file, validate_pdf_file


class Category(TimeStampedModel):
    """Government examination categories (RRB, SSC, Banking, WB State, UPSC, Defence, Teaching, Other)."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    short_code = models.CharField(max_length=30, blank=True)
    exams_covered = models.TextField(
        help_text="Comma-separated list of exams in this category (informational only; does not imply all courses are running)."
    )
    description = models.TextField(blank=True)
    icon_class = models.CharField(max_length=60, default="fa-solid fa-landmark")
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["display_order", "name"]
        verbose_name_plural = "Categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or f"category-{uuid.uuid4().hex[:6]}"
            slug = base
            idx = 1
            while Category.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{idx}"
                idx += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def exam_tags(self) -> list[str]:
        return [item.strip() for item in self.exams_covered.split(",") if item.strip()]

    def __str__(self) -> str:
        return self.name


class Course(TimeStampedModel):
    """Coaching course managed and published explicitly by authorized administrators."""

    class LearningMode(models.TextChoices):
        ONLINE = "online", "Online"
        OFFLINE = "offline", "Offline (Classroom)"
        HYBRID = "hybrid", "Hybrid (Online + Offline)"

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="courses")
    institution = models.ForeignKey(
        "core.Institution",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    code = models.CharField(max_length=40, blank=True)
    short_summary = models.CharField(max_length=300)
    description = models.TextField()
    duration = models.CharField(max_length=100, help_text="e.g., 6 Months / 24 Weeks")
    learning_mode = models.CharField(
        max_length=20,
        choices=LearningMode.choices,
        default=LearningMode.HYBRID,
    )
    fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    show_fee_publicly = models.BooleanField(
        default=False,
        help_text="Only display approved fee publicly when confirmed by institute administration.",
    )
    image = models.ImageField(
        upload_to="courses/",
        blank=True,
        null=True,
        validators=[validate_image_file],
    )
    is_active = models.BooleanField(default=True, db_index=True)
    is_featured = models.BooleanField(default=False, db_index=True)
    is_published = models.BooleanField(default=False, db_index=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_featured", "title"]
        indexes = [
            models.Index(fields=["is_published", "is_active"]),
            models.Index(fields=["category", "is_published"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or f"course-{uuid.uuid4().hex[:6]}"
            slug = base
            idx = 1
            while Course.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{idx}"
                idx += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def latest_published_syllabus(self):
        cache = getattr(self, "_prefetched_objects_cache", None)
        if cache and "syllabus_versions" in cache:
            published = [v for v in cache["syllabus_versions"] if v.status == SyllabusVersion.Status.PUBLISHED]
            published.sort(key=lambda v: (v.published_at or v.updated_at, v.updated_at), reverse=True)
            return published[0] if published else None
        return (
            self.syllabus_versions.filter(status=SyllabusVersion.Status.PUBLISHED)
            .order_by("-published_at", "-updated_at")
            .first()
        )

    def __str__(self) -> str:
        return self.title


class Subject(TimeStampedModel):
    """Subject inside a course (e.g., Quantitative Aptitude, General Awareness, Reasoning)."""

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="subjects")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30, blank=True)
    description = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["course", "name"], name="uniq_subject_per_course"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.course.title})"


class SyllabusVersion(TimeStampedModel):
    """Versioned digital syllabus for a course (supports Draft, Published, Archived)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="syllabus_versions")
    version_label = models.CharField(max_length=40, help_text="e.g., v1.0, 2026-Q4")
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True)
    syllabus_pdf = models.FileField(
        upload_to="syllabi/",
        blank=True,
        null=True,
        validators=[validate_pdf_file],
    )
    reference_material = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    last_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_syllabi",
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-published_at", "-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["course", "version_label"], name="uniq_syllabus_version_per_course"),
        ]

    def save(self, *args, **kwargs):
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    @property
    def total_chapters(self) -> int:
        return self.chapters.count()

    @property
    def total_topics(self) -> int:
        return SyllabusTopic.objects.filter(chapter__syllabus_version=self).count()

    def __str__(self) -> str:
        return f"{self.course.title} — {self.version_label} ({self.get_status_display()})"


class SyllabusChapter(TimeStampedModel):
    """Chapter inside a SyllabusVersion grouped under a Subject."""

    syllabus_version = models.ForeignKey(
        SyllabusVersion,
        on_delete=models.CASCADE,
        related_name="chapters",
    )
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="chapters")
    chapter_number = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["subject__display_order", "chapter_number", "id"]

    def __str__(self) -> str:
        return f"{self.subject.name} - Ch {self.chapter_number}: {self.title}"


class SyllabusTopic(TimeStampedModel):
    """Granular topic within a SyllabusChapter."""

    chapter = models.ForeignKey(SyllabusChapter, on_delete=models.CASCADE, related_name="topics")
    title = models.CharField(max_length=220)
    description = models.TextField(blank=True)
    learning_objectives = models.TextField(blank=True)
    reference_material = models.TextField(blank=True)
    estimated_hours = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    display_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self) -> str:
        return self.title


class StudentTopicProgress(TimeStampedModel):
    """Tracks individual student completion status for visual syllabus progress."""

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="topic_progress",
    )
    topic = models.ForeignKey(
        SyllabusTopic,
        on_delete=models.CASCADE,
        related_name="student_progress",
    )
    is_completed = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "topic"], name="uniq_student_topic_progress"),
        ]

    def __str__(self) -> str:
        return f"{self.student.student_code} - {self.topic.title}"
