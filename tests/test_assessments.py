"""Tests for Online Mock Test Engine: answer protection, negative marking, auto-submit, and privacy."""
from datetime import timedelta

from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from assessments.models import MockTest, TestAttempt
from students.models import StudentProfile


class MockTestAssessmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()
        self.student_user = User.objects.get(email="student@ambition.demo")
        self.mock_test = MockTest.objects.get(slug="rrb-ssc-foundation-mock-1")

    def test_correct_answers_not_leaked_and_scoring_with_negative_marking(self):
        self.client.force_login(self.student_user)
        # Start test
        resp_start = self.client.post(reverse("assessments:start", args=[self.mock_test.slug]))
        self.assertEqual(resp_start.status_code, 302)
        attempt = TestAttempt.objects.filter(student=self.student_user.student_profile, mock_test=self.mock_test).first()
        self.assertIsNotNone(attempt)

        # Open take_test page and verify explanations / correct answer badges are NOT in HTML
        resp_take = self.client.get(reverse("assessments:take", args=[attempt.id]))
        self.assertEqual(resp_take.status_code, 200)
        self.assertNotContains(resp_take, "Correct Option:")
        self.assertNotContains(resp_take, "15% of 240 = (15/100)")

        # Submit: Q1 correct (+2), Q2 wrong (-0.5), Q3-Q5 unanswered (0) => expected 1.50
        questions = list(self.mock_test.questions.order_by("display_order"))
        wrong_opt = "A" if questions[1].correct_option != "A" else "B"
        resp_submit = self.client.post(
            reverse("assessments:submit", args=[attempt.id]),
            {
                f"q_{questions[0].id}": questions[0].correct_option,
                f"q_{questions[1].id}": wrong_opt,
            },
        )
        self.assertRedirects(resp_submit, reverse("assessments:result", args=[attempt.id]))

        attempt.refresh_from_db()
        self.assertEqual(attempt.status, TestAttempt.Status.SUBMITTED)
        self.assertEqual(attempt.correct_count, 1)
        self.assertEqual(attempt.incorrect_count, 1)
        self.assertEqual(attempt.unanswered_count, 3)
        self.assertEqual(float(attempt.obtained_marks), 1.5)
        self.assertEqual(float(attempt.accuracy_percent), 50.0)

        # Duplicate submission attempt does not alter score
        resp_dup = self.client.post(
            reverse("assessments:submit", args=[attempt.id]),
            {f"q_{questions[2].id}": questions[2].correct_option},
        )
        self.assertRedirects(resp_dup, reverse("assessments:result", args=[attempt.id]))
        attempt.refresh_from_db()
        self.assertEqual(float(attempt.obtained_marks), 1.5)

        # Another student cannot view this attempt's result
        other = User.objects.create_user(email="peer@student.test", password="Password123!", full_name="Peer")
        StudentProfile.objects.create(user=other, full_name="Peer", mobile="9876500009")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("assessments:result", args=[attempt.id])).status_code, 403)

    def test_expired_attempt_auto_submits(self):
        self.client.force_login(self.student_user)
        attempt = TestAttempt.objects.create(
            student=self.student_user.student_profile,
            mock_test=self.mock_test,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        resp = self.client.get(reverse("assessments:take", args=[attempt.id]))
        self.assertRedirects(resp, reverse("assessments:result", args=[attempt.id]))
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, TestAttempt.Status.AUTO_SUBMITTED)
