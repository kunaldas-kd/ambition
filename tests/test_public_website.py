"""Tests for public website pages, search/filters, material permissions, truthfulness, and enquiry workflow."""
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from admissions.models import Enquiry
from core.models import Testimonial
from courses.models import Category, Course
from faculty.models import FacultyProfile
from materials.models import Material
from notices.models import Notice
from results.models import PublishedResult
from students.models import Enrolment, StudentProfile


class PublicWebsiteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data")

    def setUp(self):
        self.client = Client()

    def test_all_public_pages_render_ok(self):
        urls = [
            reverse("core:home"),
            reverse("core:about"),
            reverse("core:contact"),
            reverse("core:faq"),
            reverse("core:privacy_policy"),
            reverse("core:terms"),
            reverse("core:disclaimer"),
            reverse("courses:list"),
            reverse("courses:syllabus_directory"),
            reverse("materials:list"),
            reverse("notices:exam_updates"),
            reverse("notices:current_affairs"),
            reverse("assessments:test_series"),
            reverse("faculty:list"),
            reverse("results:list"),
            reverse("admissions:admission"),
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Failed GET {url}")

    def test_custom_404_page(self):
        resp = self.client.get("/non-existent-page-xyz/")
        self.assertEqual(resp.status_code, 404)

    def test_course_search_and_no_results_state(self):
        resp = self.client.get(reverse("courses:list"), {"q": "RRB"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "RRB NTPC")

        resp_empty = self.client.get(reverse("courses:list"), {"q": "ZXYNonExistent999"})
        self.assertEqual(resp_empty.status_code, 200)
        self.assertContains(resp_empty, "No courses found")

    def test_truthfulness_unpublished_and_unverified_records_hidden(self):
        cat = Category.objects.first()
        Course.objects.create(
            category=cat,
            title="Secret Unpublished Course",
            slug="secret-unpublished",
            short_summary="Hidden",
            description="Hidden",
            duration="3M",
            is_published=False,
        )
        FacultyProfile.objects.create(
            name="Unverified Faculty Person",
            subject="History",
            qualification="MA",
            is_verified=False,
            is_published=True,
        )
        PublishedResult.objects.create(
            student_name="Unconsented Winner",
            exam_name="SSC",
            rank_or_score="Rank 1",
            year=2026,
            is_verified=True,
            consent_obtained=False,
            is_published=True,
        )
        Testimonial.objects.create(
            student_name="Fake Review",
            exam_name="RRB",
            quote="Unverified quote",
            is_verified=False,
            consent_obtained=True,
            is_published=True,
        )

        self.assertNotContains(self.client.get(reverse("courses:list")), "Secret Unpublished Course")
        self.assertNotContains(self.client.get(reverse("faculty:list")), "Unverified Faculty Person")
        results_resp = self.client.get(reverse("results:list"))
        self.assertNotContains(results_resp, "Unconsented Winner")
        self.assertNotContains(results_resp, "Fake Review")

    def test_admission_enquiry_validation_and_whatsapp_draft(self):
        # Blank submission rejected
        resp_blank = self.client.post(reverse("admissions:admission"), {})
        self.assertEqual(resp_blank.status_code, 200)
        self.assertEqual(Enquiry.objects.count(), 0)

        # Invalid mobile rejected
        course = Course.objects.filter(is_published=True).first()
        resp_bad_mob = self.client.post(
            reverse("admissions:admission"),
            {
                "student_name": "Riya Sen",
                "mobile_number": "12345",
                "interested_exam": "SSC CGL",
                "preferred_course": course.id,
                "learning_mode": "hybrid",
                "consent_given": True,
            },
        )
        self.assertEqual(resp_bad_mob.status_code, 200)
        self.assertEqual(Enquiry.objects.count(), 0)

        # Valid submission saved & WhatsApp draft prepared
        resp_ok = self.client.post(
            reverse("admissions:admission"),
            {
                "student_name": "Riya Sen",
                "mobile_number": "+91 98765 43210",
                "email": "riya@example.com",
                "interested_exam": "SSC CGL",
                "preferred_course": course.id,
                "learning_mode": "hybrid",
                "message": "Morning batch details please",
                "consent_given": True,
                "marketing_opt_in": True,
            },
        )
        self.assertEqual(resp_ok.status_code, 200)
        self.assertEqual(Enquiry.objects.count(), 1)
        enq = Enquiry.objects.first()
        self.assertEqual(enq.mobile_number, "9876543210")
        self.assertContains(resp_ok, "https://wa.me/")
        self.assertContains(resp_ok, "must review and press Send")

    def test_material_download_permissions(self):
        public_mat = Material.objects.filter(is_public=True).first()
        resp_pub = self.client.get(reverse("materials:download", args=[public_mat.id]))
        self.assertEqual(resp_pub.status_code, 200)

        private_mat = Material.objects.filter(is_public=False).first()
        # Anonymous redirected to login
        resp_anon = self.client.get(reverse("materials:download", args=[private_mat.id]))
        self.assertEqual(resp_anon.status_code, 302)

        # Unenrolled student gets 403
        u = User.objects.create_user(email="other@student.test", password="Password123!", full_name="Other Student")
        StudentProfile.objects.create(user=u, full_name="Other Student", mobile="9876500001")
        self.client.force_login(u)
        resp_un = self.client.get(reverse("materials:download", args=[private_mat.id]))
        self.assertEqual(resp_un.status_code, 403)

        # Enrolled student gets 200
        Enrolment.objects.create(student=u.student_profile, course=private_mat.course, status=Enrolment.Status.ACTIVE)
        resp_enr = self.client.get(reverse("materials:download", args=[private_mat.id]))
        self.assertEqual(resp_enr.status_code, 200)

    def test_logged_in_student_enquiry_autofills_personal_details_only(self):
        # Anonymous visitor sees blank enquiry form
        anon_resp = self.client.get(reverse("admissions:admission"))
        self.assertEqual(anon_resp.status_code, 200)
        self.assertEqual(anon_resp.context["form"].initial, {})

        # Admin-only login should NOT autofill student personal details
        admin_u = User.objects.create_user(
            email="enquiry_admin@ambition.test",
            password="DemoPass!2026",
            full_name="Enquiry Admin",
            mobile_number="9830000001",
            role=User.Role.ADMIN,
        )
        self.client.post(
            reverse("accounts:admin_login"),
            {"email": admin_u.email, "password": "DemoPass!2026"},
        )
        admin_resp = self.client.get(reverse("admissions:admission"))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertIsNone(admin_resp.context["autofilled_student"])
        self.assertEqual(admin_resp.context["form"].initial, {})

        # Student login (even in parallel while Admin stays logged in) autofills personal details only
        student_user = User.objects.create_user(
            email="autofill.student@ambition.test",
            password="DemoPass!2026",
            full_name="Rohan Chatterjee",
            mobile_number="9876543201",
            role=User.Role.STUDENT,
        )
        student_profile = StudentProfile.objects.create(
            user=student_user,
            full_name="Rohan Chatterjee",
            mobile="9876543201",
        )
        self.client.post(
            reverse("accounts:login"),
            {"email": student_user.email, "password": "DemoPass!2026"},
        )
        stu_resp = self.client.get(reverse("admissions:admission"))
        self.assertEqual(stu_resp.status_code, 200)
        self.assertEqual(stu_resp.context["autofilled_student"], student_user)

        initial = stu_resp.context["form"].initial
        self.assertEqual(initial["student_name"], student_profile.full_name)
        self.assertEqual(initial["mobile_number"], student_profile.mobile)
        self.assertEqual(initial["email"], student_user.email)
        # Enquiry-specific fields remain unfilled for the student to specify
        self.assertNotIn("interested_exam", initial)
        self.assertNotIn("preferred_course", initial)
        self.assertNotIn("message", initial)

        # Submitting with autofilled student details + enquiry fields works cleanly and keeps personal initial on reset
        course = Course.objects.filter(is_published=True).first()
        post_resp = self.client.post(
            reverse("admissions:admission"),
            {
                "student_name": initial["student_name"],
                "mobile_number": initial["mobile_number"],
                "email": initial["email"],
                "interested_exam": "WBPSC Clerkship",
                "preferred_course": course.id,
                "learning_mode": "hybrid",
                "message": "Need evening batch timing",
                "consent_given": True,
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertTrue(Enquiry.objects.filter(email=student_user.email, interested_exam="WBPSC Clerkship").exists())
        reset_initial = post_resp.context["form"].initial
        self.assertEqual(reset_initial["student_name"], student_profile.full_name)
        self.assertEqual(reset_initial["mobile_number"], student_profile.mobile)
        self.assertEqual(reset_initial["email"], student_user.email)
        self.assertNotIn("interested_exam", reset_initial)
