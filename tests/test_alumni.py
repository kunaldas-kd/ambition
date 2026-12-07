"""Tests for Alumni & Placements section: Admin Form, Excel import, Student separation, Student portal submission, and Homepage showcase."""
import io
import tempfile

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from courses.models import Course
from results.models import Alumni
from students.models import StudentProfile


def _tiny_png_bytes() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
        b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
    )


class AlumniModuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()
        self.admin = User.objects.get(email="admin@ambition.demo")
        self.content_mgr = User.objects.get(email="content@ambition.demo")
        self.marketing_mgr = User.objects.get(email="marketing@ambition.demo")
        self.student_user = User.objects.get(email="student@ambition.demo")

    def test_admin_alumni_form_poster_upload_student_separation_and_homepage_showcase(self):
        course = Course.objects.filter(is_published=True).first()
        stu = self.student_user.student_profile
        self.assertFalse(stu.is_alumni)

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:alumni")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:alumni"), {"promote": stu.id}).status_code, 200)

        png = _tiny_png_bytes()
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp = self.client.post(
                    reverse("dashboard:alumni"),
                    {
                        "action": "save",
                        "student": stu.id,
                        "student_name": stu.full_name,
                        "phone_number": "9832112233",
                        "email": stu.user.email,
                        "course": course.id,
                        "batch_label": "Morning Batch A",
                        "passing_year": 2025,
                        "exam_cleared": "RRB NTPC",
                        "job_title": "Station Master",
                        "organization": "Indian Railways",
                        "job_category": "Railways",
                        "rank_or_roll": "Panel Rank 14",
                        "photo": SimpleUploadedFile("stu_photo.png", png, content_type="image/png"),
                        "poster_image": SimpleUploadedFile("promo_poster.png", png, content_type="image/png"),
                        "testimonial_quote": "AMBITION guidance helped me crack CBT 1 & 2.",
                        "is_verified": True,
                        "consent_obtained": True,
                        "is_published": True,
                        "is_featured": True,
                    },
                )
                self.assertRedirects(resp, reverse("dashboard:alumni"))

                stu.refresh_from_db()
                self.assertTrue(stu.is_alumni)
                alum = Alumni.objects.get(student=stu)
                self.assertEqual(alum.phone_number, "9832112233")
                self.assertTrue(bool(alum.poster_image))
                self.assertTrue(bool(alum.photo))

                # Student is separated from Current Students default tab into Separated Alumni & Alumni Directory
                cur_students_page = self.client.get(reverse("dashboard:students"))
                self.assertNotContains(cur_students_page, stu.student_code)

                sep_alumni_page = self.client.get(reverse("dashboard:students"), {"type": "alumni"})
                self.assertContains(sep_alumni_page, stu.student_code)

                # Admin Alumni directory keeps private phone number
                admin_alum_page = self.client.get(reverse("dashboard:alumni"))
                self.assertContains(admin_alum_page, "9832112233")
                self.assertContains(admin_alum_page, "Station Master")

                # Homepage bottom section shows pass-out count, job breakdown, poster/photo, and hides phone/email
                home_resp = self.client.get(reverse("core:home"))
                self.assertEqual(home_resp.status_code, 200)
                self.assertContains(home_resp, "Passed-Out &amp; Placed Alumni Showcase")
                self.assertContains(home_resp, "Station Master")
                self.assertContains(home_resp, "Indian Railways")
                self.assertContains(home_resp, "Railways: 1")
                self.assertContains(home_resp, alum.poster_image.url)
                self.assertNotContains(home_resp, "9832112233")
                self.assertNotContains(home_resp, stu.user.email)

                # Public /alumni/ shortcut & page filter cleanly and keep contacts private
                self.assertRedirects(self.client.get("/alumni/"), reverse("results:alumni_list"))
                pub_alum = self.client.get(reverse("results:alumni_list"), {"category": "Railways", "year": 2025})
                self.assertEqual(pub_alum.status_code, 200)
                self.assertContains(pub_alum, "Station Master")
                self.assertNotContains(pub_alum, "9832112233")

                # Content Manager cannot see private phone/email on /dashboard/alumni/
                self.client.force_login(self.content_mgr)
                cm_alum = self.client.get(reverse("dashboard:alumni"))
                self.assertEqual(cm_alum.status_code, 200)
                self.assertNotContains(cm_alum, "9832112233")

    def test_alumni_excel_template_and_bulk_import(self):
        course = Course.objects.filter(is_published=True).first()
        u2 = User.objects.create_user(email="bulk.alum@example.com", password="Password123!", full_name="Debjit Roy")
        sp2 = StudentProfile.objects.create(user=u2, full_name="Debjit Roy", mobile="9832009911")

        self.client.force_login(self.admin)
        tpl_resp = self.client.get(reverse("dashboard:excel_template", args=["alumni"]))
        self.assertEqual(tpl_resp.status_code, 200)
        wb_tpl = openpyxl.load_workbook(io.BytesIO(tpl_resp.content))
        self.assertIn("Import Data", wb_tpl.sheetnames)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Import Data"
        ws.append([
            "student_name", "phone_number", "email", "student_code", "course_code",
            "batch_label", "passing_year", "exam_cleared", "job_title", "organization",
            "job_category", "rank_or_roll", "testimonial_quote", "is_verified",
            "consent_obtained", "is_published", "is_featured",
        ])
        ws.append([
            "Debjit Roy", "9832009911", "bulk.alum@example.com", sp2.student_code, course.code,
            "Evening Batch", "2025", "SSC CGL", "Income Tax Inspector", "CBDT",
            "SSC", "AIR 110", "Consistent practice paid off.", "TRUE", "TRUE", "TRUE", "TRUE",
        ])
        ws.append([
            "Unverified Lead", "9832009922", "", "", course.code,
            "Batch B", "2025", "WBCS", "Officer", "WB Govt",
            "WB State", "", "", "FALSE", "TRUE", "TRUE", "FALSE",
        ])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        imp_resp = self.client.post(
            reverse("dashboard:excel_import", args=["alumni"]),
            {"excel_file": SimpleUploadedFile("alumni.xlsx", buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertRedirects(imp_resp, reverse("dashboard:alumni"))

        sp2.refresh_from_db()
        self.assertTrue(sp2.is_alumni)
        debjit = Alumni.objects.get(student=sp2)
        self.assertTrue(debjit.is_eligible_for_public)

        # Unverified row must NOT auto-publish even if is_published=TRUE in Excel
        unver = Alumni.objects.get(student_name="Unverified Lead")
        self.assertFalse(unver.is_published)
        self.assertNotContains(self.client.get(reverse("core:home")), "Unverified Lead")

    def test_student_portal_alumni_submission_and_rbac(self):
        # Marketing Manager & Student blocked from Admin Alumni Dashboard
        self.client.force_login(self.marketing_mgr)
        self.assertEqual(self.client.get(reverse("dashboard:alumni")).status_code, 403)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(reverse("dashboard:alumni")).status_code, 403)

        # Student submits placement story + photo in Student Portal -> stays pending until Admin approves
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                r_sub = self.client.post(
                    reverse("students:alumni_submit"),
                    {
                        "passing_year": 2026,
                        "exam_cleared": "IBPS PO",
                        "job_title": "Probationary Officer",
                        "organization": "State Bank of India",
                        "job_category": "Banking",
                        "rank_or_roll": "Selected",
                        "photo": SimpleUploadedFile("me.png", _tiny_png_bytes(), content_type="image/png"),
                        "testimonial_quote": "Thank you AMBITION!",
                        "consent_obtained": "on",
                    },
                )
                self.assertRedirects(r_sub, reverse("students:alumni_submit"))

                alum = Alumni.objects.get(student=self.student_user.student_profile)
                self.assertFalse(alum.is_verified)
                self.assertFalse(alum.is_published)
                self.assertNotContains(self.client.get(reverse("core:home")), "Probationary Officer")

                # Admin verifies & publishes -> now appears on homepage
                self.client.force_login(self.admin)
                self.client.post(
                    reverse("dashboard:alumni"),
                    {"action": "verify_publish", "alumni_id": alum.id},
                )
                alum.refresh_from_db()
                self.assertTrue(alum.is_eligible_for_public)
                self.assertContains(self.client.get(reverse("core:home")), "Probationary Officer")
                self.assertContains(self.client.get(reverse("core:home")), "Banking: 1")
