"""Evaluation and security helpers for the online mock test engine."""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Answer, MockTest, TestAttempt


def evaluate_attempt(attempt: TestAttempt, auto_submitted: bool = False) -> TestAttempt:
    """
    Evaluate all recorded answers for a TestAttempt atomically, enforcing negative marking
    and preventing duplicate re-evaluation after submission.
    """
    with transaction.atomic():
        attempt = TestAttempt.objects.select_for_update().select_related("mock_test").get(pk=attempt.pk)
        if attempt.is_completed:
            return attempt

        questions = list(attempt.mock_test.questions.all().order_by("display_order", "id"))
        answer_map = {a.question_id: a for a in attempt.answers.select_related("question")}

        total_score = Decimal("0.00")
        correct_count = 0
        incorrect_count = 0
        unanswered_count = 0

        for q in questions:
            ans = answer_map.get(q.id)
            if not ans or not ans.selected_option:
                unanswered_count += 1
                if ans:
                    ans.is_correct = False
                    ans.marks_awarded = Decimal("0.00")
                    ans.save(update_fields=["is_correct", "marks_awarded", "updated_at"])
                continue

            if ans.selected_option == q.correct_option:
                correct_count += 1
                ans.is_correct = True
                ans.marks_awarded = q.marks
                total_score += q.marks
            else:
                incorrect_count += 1
                ans.is_correct = False
                neg = Decimal("0.00")
                if attempt.mock_test.negative_marking_enabled:
                    neg = q.negative_marks if q.negative_marks > 0 else attempt.mock_test.default_negative_marks
                ans.marks_awarded = -neg
                total_score -= neg
            ans.save(update_fields=["is_correct", "marks_awarded", "updated_at"])

        attempted_total = correct_count + incorrect_count
        accuracy = (
            (Decimal(correct_count) / Decimal(attempted_total) * Decimal("100.00")).quantize(Decimal("0.01"))
            if attempted_total > 0
            else Decimal("0.00")
        )
        now = timezone.now()
        elapsed = max(0, int((min(now, attempt.expires_at) - attempt.started_at).total_seconds()))

        attempt.obtained_marks = total_score
        attempt.correct_count = correct_count
        attempt.incorrect_count = incorrect_count
        attempt.unanswered_count = unanswered_count
        attempt.accuracy_percent = accuracy
        attempt.time_taken_seconds = elapsed
        attempt.submitted_at = now
        attempt.status = (
            TestAttempt.Status.AUTO_SUBMITTED if auto_submitted else TestAttempt.Status.SUBMITTED
        )
        attempt.is_passed = total_score >= attempt.mock_test.passing_marks
        attempt.save()
        return attempt


def build_subject_breakdown(attempt: TestAttempt) -> list[dict]:
    """Compute subject-wise marks and accuracy for a completed attempt."""
    stats = defaultdict(lambda: {"subject": "", "total": 0, "correct": 0, "incorrect": 0, "unanswered": 0, "marks": Decimal("0.00")})
    questions = attempt.mock_test.questions.all()
    answer_map = {a.question_id: a for a in attempt.answers.all()}

    for q in questions:
        bucket = stats[q.subject_name]
        bucket["subject"] = q.subject_name
        bucket["total"] += 1
        ans = answer_map.get(q.id)
        if not ans or not ans.selected_option:
            bucket["unanswered"] += 1
        elif ans.is_correct:
            bucket["correct"] += 1
            bucket["marks"] += ans.marks_awarded
        else:
            bucket["incorrect"] += 1
            bucket["marks"] += ans.marks_awarded

    rows = []
    for data in stats.values():
        attempted = data["correct"] + data["incorrect"]
        data["accuracy"] = round((data["correct"] / attempted) * 100, 1) if attempted else 0.0
        rows.append(data)
    return rows


def student_eligible_tests_queryset(student):
    """Return MockTests published and accessible to the given StudentProfile."""
    from django.db.models import Q
    from students.models import Enrolment

    active_enrolments = Enrolment.objects.filter(student=student, status=Enrolment.Status.ACTIVE)
    course_ids = list(active_enrolments.values_list("course_id", flat=True))
    batch_ids = list(active_enrolments.exclude(batch__isnull=True).values_list("batch_id", flat=True))

    return (
        MockTest.objects.filter(is_published=True)
        .filter(
            Q(assigned_batches__in=batch_ids)
            | Q(course_id__in=course_ids, assigned_batches__isnull=True)
            | Q(is_public_preview=True, assigned_batches__isnull=True, course__isnull=True)
        )
        .distinct()
        .select_related("course", "category")
    )
