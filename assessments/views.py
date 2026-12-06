"""Public test series and secure student mock-test taking & evaluation views."""
from datetime import timedelta
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.models import User
from core.permissions import role_required
from core.validators import parse_int_id

from .models import Answer, MockTest, Question, TestAttempt
from .services import build_subject_breakdown, evaluate_attempt, student_eligible_tests_queryset


def test_series_view(request):
    tests = MockTest.objects.filter(is_published=True, is_public_preview=True).select_related("course", "category")
    return render(request, "public/test_series.html", {"tests": tests})


def _require_student_profile(request):
    if not hasattr(request.user, "student_profile"):
        raise PermissionDenied("Only registered students can take mock tests.")
    return request.user.student_profile


@login_required
@role_required(User.Role.STUDENT)
def test_instructions_view(request, slug):
    student = _require_student_profile(request)
    mock_test = get_object_or_404(student_eligible_tests_queryset(student), slug=slug)
    existing_attempts = TestAttempt.objects.filter(student=student, mock_test=mock_test).order_by("-started_at")
    in_progress = existing_attempts.filter(status=TestAttempt.Status.IN_PROGRESS).first()
    completed = existing_attempts.filter(status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]).first()

    return render(
        request,
        "students/test_instructions.html",
        {
            "mock_test": mock_test,
            "question_count": mock_test.questions.count(),
            "in_progress": in_progress,
            "completed": completed,
            "existing_attempts": existing_attempts,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def start_test_view(request, slug):
    student = _require_student_profile(request)
    mock_test = get_object_or_404(student_eligible_tests_queryset(student), slug=slug)

    now = timezone.now()
    if mock_test.scheduled_start and now < mock_test.scheduled_start:
        messages.error(request, "This mock test has not opened yet.")
        return redirect("assessments:instructions", slug=slug)
    if mock_test.scheduled_end and now > mock_test.scheduled_end:
        messages.error(request, "The scheduled window for this mock test has ended.")
        return redirect("assessments:instructions", slug=slug)

    in_progress = TestAttempt.objects.filter(
        student=student, mock_test=mock_test, status=TestAttempt.Status.IN_PROGRESS
    ).first()
    if in_progress:
        if now >= in_progress.expires_at:
            evaluate_attempt(in_progress, auto_submitted=True)
            if not mock_test.allow_retake:
                messages.warning(request, "Your previous attempt expired and was auto-submitted.")
                return redirect("assessments:result", attempt_id=in_progress.id)
        else:
            return redirect("assessments:take", attempt_id=in_progress.id)

    already_completed = TestAttempt.objects.filter(
        student=student,
        mock_test=mock_test,
        status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED],
    ).first()
    if already_completed and not mock_test.allow_retake:
        messages.info(request, "You have already submitted this mock test. Viewing your recorded result.")
        return redirect("assessments:result", attempt_id=already_completed.id)

    duration = max(1, mock_test.duration_minutes or 1)
    expires_at = now + timedelta(minutes=duration)
    if mock_test.scheduled_end and mock_test.scheduled_end < expires_at:
        expires_at = mock_test.scheduled_end

    attempt = TestAttempt.objects.create(
        student=student,
        mock_test=mock_test,
        expires_at=expires_at,
    )
    return redirect("assessments:take", attempt_id=attempt.id)


@login_required
@role_required(User.Role.STUDENT)
def take_test_view(request, attempt_id):
    student = _require_student_profile(request)
    attempt = get_object_or_404(TestAttempt.objects.select_related("mock_test"), pk=attempt_id)
    if attempt.student_id != student.id:
        raise PermissionDenied("You cannot access another student's test attempt.")

    if attempt.is_completed:
        return redirect("assessments:result", attempt_id=attempt.id)

    now = timezone.now()
    if now >= attempt.expires_at:
        evaluate_attempt(attempt, auto_submitted=True)
        messages.warning(request, "Time expired. Your test was automatically submitted and evaluated.")
        return redirect("assessments:result", attempt_id=attempt.id)

    # Note: Do NOT pass correct_option or explanation to template during active attempt!
    questions = list(
        attempt.mock_test.questions.only(
            "id",
            "display_order",
            "subject_name",
            "question_text",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "marks",
        ).order_by("display_order", "id")
    )
    answers_map = {a.question_id: a for a in attempt.answers.all()}
    question_rows = [
        {
            "question": q,
            "selected": answers_map[q.id].selected_option if q.id in answers_map else "",
            "marked": answers_map[q.id].is_marked_for_review if q.id in answers_map else False,
        }
        for q in questions
    ]
    remaining_seconds = max(0, int((attempt.expires_at - now).total_seconds()))

    return render(
        request,
        "students/take_test.html",
        {
            "attempt": attempt,
            "mock_test": attempt.mock_test,
            "question_rows": question_rows,
            "remaining_seconds": remaining_seconds,
        },
    )


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def save_answer_api(request, attempt_id):
    if not hasattr(request.user, "student_profile"):
        return JsonResponse({"error": "Student profile not found."}, status=403)
    student = request.user.student_profile
    attempt = get_object_or_404(TestAttempt, pk=attempt_id)
    if attempt.student_id != student.id:
        return JsonResponse({"error": "Forbidden"}, status=403)
    if attempt.is_completed:
        return JsonResponse({"error": "Test already submitted"}, status=400)
    if timezone.now() >= attempt.expires_at:
        evaluate_attempt(attempt, auto_submitted=True)
        return JsonResponse({"expired": True, "redirect": f"/tests/attempt/{attempt.id}/result/"}, status=200)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = request.POST

    if not isinstance(payload, dict):
        return JsonResponse({"error": "Invalid JSON payload"}, status=400)

    question_id = parse_int_id(payload.get("question_id"))
    if not question_id:
        return JsonResponse({"error": "Invalid question ID"}, status=400)
    selected_option = (payload.get("selected_option") or "").strip().upper()
    marked = bool(payload.get("is_marked_for_review", False))

    if selected_option not in {"", "A", "B", "C", "D"}:
        return JsonResponse({"error": "Invalid option"}, status=400)

    question = get_object_or_404(Question, pk=question_id, mock_test=attempt.mock_test)
    Answer.objects.update_or_create(
        attempt=attempt,
        question=question,
        defaults={
            "selected_option": selected_option,
            "is_marked_for_review": marked,
        },
    )
    return JsonResponse({"saved": True})


@login_required
@role_required(User.Role.STUDENT)
@require_http_methods(["POST"])
def submit_test_view(request, attempt_id):
    student = _require_student_profile(request)
    attempt = get_object_or_404(TestAttempt.objects.select_related("mock_test"), pk=attempt_id)
    if attempt.student_id != student.id:
        raise PermissionDenied("You cannot submit another student's test attempt.")

    if attempt.is_completed:
        messages.info(request, "This test attempt was already submitted.")
        return redirect("assessments:result", attempt_id=attempt.id)

    # Persist any final form-submitted radio selections (including cleared selections)
    existing_answers = {a.question_id: a for a in attempt.answers.all()}
    for q in attempt.mock_test.questions.all():
        field_val = (request.POST.get(f"q_{q.id}") or "").strip().upper()
        marked_val = bool(request.POST.get(f"review_{q.id}"))
        if field_val in {"A", "B", "C", "D"} or marked_val:
            Answer.objects.update_or_create(
                attempt=attempt,
                question=q,
                defaults={
                    "selected_option": field_val if field_val in {"A", "B", "C", "D"} else "",
                    "is_marked_for_review": marked_val,
                },
            )
        elif q.id in existing_answers:
            ans = existing_answers[q.id]
            ans.selected_option = ""
            ans.is_marked_for_review = False
            ans.save(update_fields=["selected_option", "is_marked_for_review", "updated_at"])

    auto_expired = timezone.now() >= attempt.expires_at or request.POST.get("auto_submit") == "1"
    evaluate_attempt(attempt, auto_submitted=auto_expired)
    messages.success(request, "Test submitted and evaluated successfully.")
    return redirect("assessments:result", attempt_id=attempt.id)


@login_required
def attempt_result_view(request, attempt_id):
    attempt = get_object_or_404(
        TestAttempt.objects.select_related("student", "student__user", "mock_test"),
        pk=attempt_id,
    )
    # Enforce privacy: students can only view their own attempt; ops admin or assigned faculty can review
    if request.user.is_student_user:
        if not hasattr(request.user, "student_profile") or attempt.student_id != request.user.student_profile.id:
            raise PermissionDenied("You cannot view another student's test result.")
    elif request.user.is_admin_staff:
        pass
    elif request.user.is_faculty_member and hasattr(request.user, "faculty_profile"):
        from academics.models import Batch
        from students.models import Enrolment

        fac = request.user.faculty_profile
        assigned_batch_ids = Batch.objects.filter(faculty=fac).values_list("id", flat=True)
        student_in_assigned_batch = Enrolment.objects.filter(
            student=attempt.student,
            batch_id__in=assigned_batch_ids,
            status=Enrolment.Status.ACTIVE,
        ).exists()
        if not student_in_assigned_batch:
            raise PermissionDenied("You can only view test results for students in your assigned batches.")
    else:
        raise PermissionDenied("Unauthorized.")

    if not attempt.is_completed:
        if request.user.is_student_user:
            return redirect("assessments:take", attempt_id=attempt.id)
        messages.info(request, "This test attempt is still in progress.")

    answers_map = {a.question_id: a for a in attempt.answers.all()}
    review_rows = [
        {
            "question": q,
            "answer": answers_map.get(q.id),
        }
        for q in attempt.mock_test.questions.all().order_by("display_order", "id")
    ]
    subject_breakdown = build_subject_breakdown(attempt)

    return render(
        request,
        "students/test_result.html",
        {
            "attempt": attempt,
            "mock_test": attempt.mock_test,
            "review_rows": review_rows,
            "subject_breakdown": subject_breakdown,
        },
    )
