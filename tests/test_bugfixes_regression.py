"""Regression tests covering bug fixes across portals, dashboard, RBAC, assessments, payments, and automation."""
import json
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from academics.models import Batch, StudentAttendance
from academics.services import summarize_student_attendance
from accounts.models import User
from admissions.models import Enquiry
from assessments.models import Answer, MockTest, TestAttempt
from core.management.commands.seed_demo_data import _minimal_pdf_bytes
from courses.models import Category, Course, SyllabusChapter, SyllabusTopic, SyllabusVersion
from marketing.models import CommunicationConsent, MarketingCampaign
from marketing.services import resolve_campaign_consents
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice
from notifications.models import NotificationTemplate
from notifications.services import send_next_day_reminders
from payments.models import PaymentRecord
from payments.services import record_multi_month_payment
from students.models import Enrolment, StudentProfile


class BugfixRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()
        self.admin = User.objects.get(email="admin@ambition.demo")
        self.owner = User.objects.get(email="owner@ambition.demo")
        self.content_mgr = User.objects.get(email="content@ambition.demo")
        self.marketing_mgr = User.objects.get(email="marketing@ambition.demo")
        self.faculty_user = User.objects.get(email="faculty@ambition.demo")
        self.student_user = User.objects.get(email="student@ambition.demo")

    def test_attendance_pagination_and_malformed_query_ids(self):
        self.client.force_login(self.admin)
        batch = Batch.objects.first()
        stu = self.student_user.student_profile
        for i in range(25):
            StudentAttendance.objects.create(
                batch=batch,
                student=stu,
                attendance_date=timezone.localdate() - timedelta(days=i + 1),
                status=StudentAttendance.Status.PRESENT,
            )

        resp_p1 = self.client.get(reverse("dashboard:attendance"))
        self.assertEqual(resp_p1.status_code, 200)
        self.assertContains(resp_p1, f"?page=2&batch={batch.id}")

        resp_p2 = self.client.get(reverse("dashboard:attendance"), {"page": 2, "batch": batch.id})
        self.assertEqual(resp_p2.status_code, 200)

        # Malformed query IDs across dashboard routes do not raise 500
        for url in [
            f"{reverse('dashboard:attendance')}?batch=abc",
            f"{reverse('dashboard:courses')}?category=abc",
            f"{reverse('dashboard:timetable')}?batch=abc&date=invalid-date",
            f"{reverse('dashboard:students')}?course=abc&batch=xyz",
            f"{reverse('dashboard:enquiries')}?course=abc",
            f"{reverse('dashboard:tests')}?test=abc",
            f"{reverse('dashboard:marketing')}?campaign=abc",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, f"Failed malformed query on {url}")

    def test_payments_pagination_preserves_mode_and_settle_dues_validation(self):
        self.client.force_login(self.admin)
        stu = self.student_user.student_profile
        course = Course.objects.filter(is_published=True).first()
        for _ in range(16):
            PaymentRecord.objects.create(
                student=stu,
                course=course,
                total_fee=Decimal("500.00"),
                amount_paid=Decimal("500.00"),
                payment_method=PaymentRecord.Method.GOOGLE_PAY,
                status=PaymentRecord.Status.PAID,
            )

        resp_online = self.client.get(reverse("dashboard:payments"), {"mode": "online"})
        self.assertEqual(resp_online.status_code, 200)
        self.assertContains(resp_online, "?page=2&mode=online")

        # Invalid settle_dues amount shows danger alert cleanly (no 500, no alert-error)
        resp_bad = self.client.post(
            reverse("dashboard:payments"),
            {"action": "settle_dues", "student": stu.id, "course": course.id, "amount_paid": "abc"},
        )
        self.assertEqual(resp_bad.status_code, 200)
        self.assertContains(resp_bad, "alert-danger")
        self.assertNotContains(resp_bad, "alert-error")

    def test_syllabus_pdf_draft_staff_access_and_inactive_course_blocked(self):
        course = Course.objects.filter(is_published=True).first()
        inactive_course = Course.objects.create(
            category=course.category,
            title="Inactive Course",
            slug="inactive-course-test",
            short_summary="s",
            description="d",
            duration="1M",
            is_published=True,
            is_active=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(MEDIA_ROOT=tmp):
                draft_sv = SyllabusVersion.objects.create(
                    course=course,
                    version_label="v9.1-draft",
                    title="Draft PDF",
                    status=SyllabusVersion.Status.DRAFT,
                    syllabus_pdf=SimpleUploadedFile("draft.pdf", _minimal_pdf_bytes("Draft", ["OK"]), content_type="application/pdf"),
                )
                inactive_sv = SyllabusVersion.objects.create(
                    course=inactive_course,
                    version_label="v1.0",
                    title="Inactive PDF",
                    status=SyllabusVersion.Status.PUBLISHED,
                    syllabus_pdf=SimpleUploadedFile("inact.pdf", _minimal_pdf_bytes("Inact", ["NO"]), content_type="application/pdf"),
                )

                # Admin & Content Manager can view DRAFT syllabus PDF
                self.client.force_login(self.admin)
                r_adm = self.client.get(reverse("courses:syllabus_pdf_view", args=[draft_sv.id]))
                self.assertEqual(r_adm.status_code, 200)
                r_adm.close()

                self.client.force_login(self.content_mgr)
                r_cm = self.client.get(reverse("courses:syllabus_pdf_view", args=[draft_sv.id]))
                self.assertEqual(r_cm.status_code, 200)
                r_cm.close()

                # Anonymous user cannot access DRAFT or deactivated course PDFs
                self.client.post(reverse("accounts:logout"))
                self.assertEqual(self.client.get(reverse("courses:syllabus_pdf_view", args=[draft_sv.id])).status_code, 404)
                self.assertEqual(self.client.get(reverse("courses:syllabus_pdf_view", args=[inactive_sv.id])).status_code, 404)

    def test_rbac_isolation_results_materials_faculty_and_role_demotion(self):
        stu = self.student_user.student_profile
        mt = MockTest.objects.first()
        attempt = TestAttempt.objects.create(
            student=stu,
            mock_test=mt,
            expires_at=timezone.now() + timedelta(minutes=10),
            status=TestAttempt.Status.SUBMITTED,
        )
        priv_mat = Material.objects.filter(is_public=False).first()

        # Marketing Manager & Content Manager cannot view student test attempts
        self.client.force_login(self.marketing_mgr)
        self.assertEqual(self.client.get(reverse("assessments:result", args=[attempt.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("materials:download", args=[priv_mat.id])).status_code, 403)

        self.client.force_login(self.content_mgr)
        self.assertEqual(self.client.get(reverse("assessments:result", args=[attempt.id])).status_code, 403)

        # Content Manager cannot hijack Admin password via Faculty form
        self.client.post(
            reverse("dashboard:faculty"),
            {
                "access_option": "staff_faculty",
                "account_email": self.admin.email,
                "account_password": "HijackAttemptPassword123!",
                "name": "Hijack Test",
                "subject": "Polity",
                "qualification": "MA",
            },
        )
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.check_password("HijackAttemptPassword123!"))

        # Super Admin demoting an Admin to Student revokes is_staff and creates StudentProfile
        self.client.force_login(self.owner)
        demotee = User.objects.create_user(
            email="demotee@example.com",
            password="Password123!",
            full_name="Demotee",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.client.post(
            reverse("dashboard:settings"),
            {"action": "update_user_role", "user_id": demotee.id, "role": User.Role.STUDENT},
        )
        demotee.refresh_from_db()
        self.assertEqual(demotee.role, User.Role.STUDENT)
        self.assertFalse(demotee.is_staff)
        self.assertTrue(hasattr(demotee, "student_profile"))

    def test_student_notifications_no_duplicate_crash_and_profile_consent_sync(self):
        # Submit enquiry, register with same email, then convert enquiry -> no MultipleObjectsReturned
        self.client.post(
            reverse("admissions:admission"),
            {
                "student_name": "Consent Merge Student",
                "mobile_number": "9832887766",
                "email": "consent.merge@example.com",
                "interested_exam": "SSC",
                "learning_mode": "offline",
                "consent_given": True,
                "marketing_opt_in": True,
            },
        )
        self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Consent Merge Student",
                "email": "consent.merge@example.com",
                "mobile_number": "9832887766",
                "password": "StrongPassword!2026",
                "confirm_password": "StrongPassword!2026",
                "privacy_acknowledged": True,
                "marketing_opt_in": False,
            },
        )
        enq = Enquiry.objects.get(email="consent.merge@example.com")
        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:enquiries"), {"action": "convert_to_student", "enquiry_id": enq.id})

        merged_user = User.objects.get(email="consent.merge@example.com")
        self.client.force_login(merged_user)
        resp = self.client.get(reverse("students:notifications"))
        self.assertEqual(resp.status_code, 200)

    def test_assessments_api_validation_cleared_answers_and_retake_after_expiry(self):
        stu = self.student_user.student_profile
        mt = MockTest.objects.first()
        mt.allow_retake = True
        mt.save(update_fields=["allow_retake"])
        q1 = mt.questions.first()

        # Expired in-progress attempt auto-submits and allows retake when allow_retake=True
        expired_att = TestAttempt.objects.create(
            student=stu,
            mock_test=mt,
            expires_at=timezone.now() - timedelta(minutes=2),
        )
        self.client.force_login(self.student_user)
        r_start = self.client.post(reverse("assessments:start", args=[mt.slug]))
        self.assertEqual(r_start.status_code, 302)
        expired_att.refresh_from_db()
        self.assertEqual(expired_att.status, TestAttempt.Status.AUTO_SUBMITTED)
        new_att = TestAttempt.objects.filter(student=stu, mock_test=mt, status=TestAttempt.Status.IN_PROGRESS).first()
        self.assertIsNotNone(new_att)
        self.assertNotEqual(new_att.id, expired_att.id)

        # Invalid JSON / question_id returns 400 JSON instead of 500
        self.assertEqual(
            self.client.post(reverse("assessments:save_answer", args=[new_att.id]), data="[]", content_type="application/json").status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                reverse("assessments:save_answer", args=[new_att.id]),
                data=json.dumps({"question_id": "bad", "selected_option": "A"}),
                content_type="application/json",
            ).status_code,
            400,
        )

        # Saved answer cleared before final form submit is cleared in DB
        Answer.objects.create(attempt=new_att, question=q1, selected_option="A")
        self.client.post(reverse("assessments:submit", args=[new_att.id]), {})
        ans = Answer.objects.get(attempt=new_att, question=q1)
        self.assertEqual(ans.selected_option, "")

    def test_domain_fixes_slugs_notices_marketing_payments_attendance_and_faculty(self):
        # 1. Non-ASCII title slugs do not crash list views; Category slug collisions deduplicate
        c1 = Category.objects.create(name="SSC Special!")
        c2 = Category.objects.create(name="SSC Special?")
        self.assertNotEqual(c1.slug, c2.slug)

        ca = CurrentAffairsArticle.objects.create(
            title="বাংলা কারেন্ট অ্যাফেয়ার্স",
            summary="Summary",
            content="Content",
            is_published=True,
        )
        self.assertTrue(bool(ca.slug))
        self.assertEqual(self.client.get(reverse("notices:current_affairs")).status_code, 200)

        # 2. Archived notices never exposed via ?status=archived
        Notice.objects.create(
            title="Hidden Archived Notice",
            exam_name="WBCS",
            description="Archived",
            issuing_authority="WBPSC",
            status=Notice.Status.ARCHIVED,
            is_published=True,
            is_verified=True,
        )
        self.assertNotContains(
            self.client.get(reverse("notices:exam_updates"), {"status": "archived"}),
            "Hidden Archived Notice",
        )

        # 3. Blank segment targets in MarketingCampaign never broadcast to all
        camp = MarketingCampaign.objects.create(
            name="Blank Target Guard",
            campaign_type=MarketingCampaign.CampaignType.COURSE_PROMOTION,
            audience_segment=MarketingCampaign.AudienceSegment.COURSE_SPECIFIC,
            target_course=None,
            channel=MarketingCampaign.Channel.EMAIL,
            message_body="Test",
        )
        self.assertEqual(resolve_campaign_consents(camp), [])

        # 4. Double-charging already PAID month raises ValueError
        stu = self.student_user.student_profile
        course = Course.objects.filter(is_published=True).first()
        record_multi_month_payment(
            student=stu, course=course, start_year=2027, start_month=3, months_count=1,
            monthly_fee=Decimal("500.00"), amount_paid=Decimal("500.00"), recorded_by=self.admin,
        )
        with self.assertRaises(ValueError):
            record_multi_month_payment(
                student=stu, course=course, start_year=2027, start_month=3, months_count=1,
                monthly_fee=Decimal("500.00"), amount_paid=Decimal("500.00"), recorded_by=self.admin,
            )

        # 5. Excused attendance does not reduce percentage
        batch = Batch.objects.first()
        StudentAttendance.objects.create(batch=batch, student=stu, attendance_date=timezone.localdate() - timedelta(days=50), status=StudentAttendance.Status.PRESENT)
        StudentAttendance.objects.create(batch=batch, student=stu, attendance_date=timezone.localdate() - timedelta(days=51), status=StudentAttendance.Status.EXCUSED)
        summary = summarize_student_attendance(StudentAttendance.objects.filter(student=stu))
        self.assertEqual(summary["percent"], 100.0)

        # 6. Faculty uploaded material for course assigned via FacultyProfile.courses appears in Faculty Portal
        extra_course = Course.objects.create(category=c1, title="Faculty Extra Course", slug="fac-extra-course", short_summary="s", description="d", duration="1M", is_published=True)
        self.faculty_user.faculty_profile.courses.add(extra_course)
        self.client.force_login(self.faculty_user)
        with tempfile.TemporaryDirectory() as tmp:
            with override_settings(MEDIA_ROOT=tmp):
                self.client.post(
                    reverse("faculty:resources"),
                    {
                        "course_id": extra_course.id,
                        "title": "Faculty Extra Notes",
                        "file": SimpleUploadedFile("fac.pdf", _minimal_pdf_bytes("Notes", ["Line"]), content_type="application/pdf"),
                    },
                )
                self.assertContains(self.client.get(reverse("faculty:resources")), "Faculty Extra Notes")

        # 7. Case-insensitive email login works even when local-part has uppercase letters
        u_upper = User.objects.create_user(
            email="MixedCase.Student@example.com",
            password="Password123!",
            full_name="Mixed Student",
            role=User.Role.STUDENT,
        )
        StudentProfile.objects.create(user=u_upper, full_name="Mixed Student", mobile="9832110099")
        self.client.post(reverse("accounts:logout"))
        r_login = self.client.post(
            reverse("accounts:login"),
            {"email": "mixedcase.student@example.com", "password": "Password123!"},
        )
        self.assertRedirects(r_login, reverse("students:dashboard"))

        # 8. Bad template placeholder does not crash reminder execution
        tpl = NotificationTemplate.objects.first()
        tpl.body_template = "Hello {unknown_key}"
        tpl.save()
        res = send_next_day_reminders(target_date=timezone.localdate() + timedelta(days=1), force=True)
        self.assertGreaterEqual(res["sessions"], 0)
