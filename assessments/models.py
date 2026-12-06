"""Online mock test, question bank, attempt, and answer models."""
from decimal import Decimal
import uuid

from django.db import models
from django.utils.text import slugify

from core.models import TimeStampedModel


class MockTest(TimeStampedModel):
    """Timed mock test with configurable negative marking and batch assignment."""

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mock_tests",
    )
    category = models.ForeignKey(
        "courses.Category",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mock_tests",
    )
    assigned_batches = models.ManyToManyField(
        "academics.Batch",
        blank=True,
        related_name="mock_tests",
    )
    instructions = models.TextField(
        default="Read each question carefully. Select the best option. Auto-submission occurs when timer ends."
    )
    duration_minutes = models.PositiveIntegerField(default=30)
    total_marks = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"))
    passing_marks = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"))
    negative_marking_enabled = models.BooleanField(default=False)
    default_negative_marks = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.25"))
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    allow_retake = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False, db_index=True)
    is_public_preview = models.BooleanField(
        default=True,
        help_text="Show metadata on the public Test Series page (students must log in to attempt).",
    )
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:200] or f"test-{uuid.uuid4().hex[:6]}"
            slug = base
            idx = 1
            while MockTest.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{idx}"
                idx += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def recalculate_total_marks(self):
        total = self.questions.aggregate(total=models.Sum("marks"))["total"] or Decimal("0.00")
        self.total_marks = total
        self.save(update_fields=["total_marks", "updated_at"])

    def __str__(self) -> str:
        return self.title


class Question(TimeStampedModel):
    """Multiple-choice question with server-protected correct option."""

    class Difficulty(models.TextChoices):
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"

    class OptionChoice(models.TextChoices):
        A = "A", "Option A"
        B = "B", "Option B"
        C = "C", "Option C"
        D = "D", "Option D"

    mock_test = models.ForeignKey(MockTest, on_delete=models.CASCADE, related_name="questions")
    subject_name = models.CharField(max_length=100, default="General")
    topic_name = models.CharField(max_length=150, blank=True)
    difficulty = models.CharField(
        max_length=20,
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
    )
    question_text = models.TextField()
    option_a = models.TextField()
    option_b = models.TextField()
    option_c = models.TextField()
    option_d = models.TextField()
    correct_option = models.CharField(max_length=1, choices=OptionChoice.choices)
    explanation = models.TextField(blank=True)
    marks = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("1.00"))
    negative_marks = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    display_order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["display_order", "id"]

    def __str__(self) -> str:
        return f"Q{self.display_order}: {self.question_text[:60]}"


class TestAttempt(TimeStampedModel):
    """Student's timed attempt on a MockTest."""

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In Progress"
        SUBMITTED = "submitted", "Submitted"
        AUTO_SUBMITTED = "auto_submitted", "Auto-Submitted (Time Expired)"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="test_attempts",
    )
    mock_test = models.ForeignKey(
        MockTest,
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    started_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.IN_PROGRESS,
        db_index=True,
    )
    obtained_marks = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"))
    correct_count = models.PositiveIntegerField(default=0)
    incorrect_count = models.PositiveIntegerField(default=0)
    unanswered_count = models.PositiveIntegerField(default=0)
    accuracy_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    time_taken_seconds = models.PositiveIntegerField(default=0)
    is_passed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["student", "mock_test", "status"]),
        ]

    @property
    def is_completed(self) -> bool:
        return self.status in {self.Status.SUBMITTED, self.Status.AUTO_SUBMITTED}

    def __str__(self) -> str:
        return f"{self.student.full_name} - {self.mock_test.title} ({self.get_status_display()})"


class Answer(TimeStampedModel):
    """Recorded answer per question within a TestAttempt."""

    attempt = models.ForeignKey(TestAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    selected_option = models.CharField(
        max_length=1,
        choices=Question.OptionChoice.choices,
        blank=True,
    )
    is_marked_for_review = models.BooleanField(default=False)
    is_correct = models.BooleanField(default=False)
    marks_awarded = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["attempt", "question"], name="uniq_answer_per_attempt_question"),
        ]

    def __str__(self) -> str:
        return f"Attempt #{self.attempt_id} - Q#{self.question_id}: {self.selected_option or '-'}"
