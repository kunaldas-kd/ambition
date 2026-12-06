"""Smoke tests verifying every Student Portal, Faculty Portal, and Admin Dashboard view renders without errors."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from academics.models import Batch
from accounts.models import User
from core.models import SiteSetting
from courses.models import Course


class PortalAndDashboardRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()

    def test_student_portal_pages_render_ok(self):
        student = User.objects.get(email="student@ambition.demo")
        course = Course.objects.filter(is_published=True).first()
        self.client.force_login(student)
        for url in [
            reverse("students:dashboard"),
            reverse("students:courses"),
            reverse("students:syllabus", args=[course.id]),
            reverse("students:timetable"),
            reverse("students:attendance"),
            reverse("students:materials"),
            reverse("students:tests_results"),
            reverse("students:payments"),
            reverse("students:notifications"),
            reverse("students:profile"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Student route failed: {url}")

    def test_faculty_portal_pages_render_ok(self):
        faculty = User.objects.get(email="faculty@ambition.demo")
        batch = Batch.objects.first()
        self.client.force_login(faculty)
        for url in [
            reverse("faculty:dashboard"),
            reverse("faculty:batch_detail", args=[batch.id]),
            reverse("faculty:resources"),
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Faculty route failed: {url}")

    def test_all_20_admin_dashboard_routes_render_ok(self):
        owner = User.objects.get(email="owner@ambition.demo")
        self.client.force_login(owner)
        for name in [
            "dashboard:home",
            "dashboard:students",
            "dashboard:faculty",
            "dashboard:courses",
            "dashboard:categories",
            "dashboard:syllabus",
            "dashboard:batches",
            "dashboard:timetable",
            "dashboard:attendance",
            "dashboard:enquiries",
            "dashboard:enrolments",
            "dashboard:materials",
            "dashboard:notices",
            "dashboard:tests",
            "dashboard:results",
            "dashboard:reminders",
            "dashboard:marketing",
            "dashboard:notifications",
            "dashboard:payments",
            "dashboard:reports",
            "dashboard:settings",
        ]:
            url = reverse(name)
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Admin dashboard route failed: {name}")

        # /admin/ shortcut and quick search on /dashboard/?q=RRB
        self.assertRedirects(self.client.get("/admin/"), reverse("dashboard:home"))
        resp_q = self.client.get(reverse("dashboard:home"), {"q": "RRB"})
        self.assertEqual(resp_q.status_code, 200)
        self.assertContains(resp_q, 'Quick Search Results for "RRB"')

    def test_ambition_details_and_logo_upload_setup(self):
        import tempfile

        owner = User.objects.get(email="owner@ambition.demo")
        self.client.force_login(owner)
        self.assertEqual(self.client.get(reverse("dashboard:setup")).status_code, 200)
        self.assertNotContains(self.client.get(reverse("core:home")), "08:00 AM - 07:00 PM IST")

        # 1x1 valid PNG bytes
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
            b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        logo_file = SimpleUploadedFile("ambition-logo.png", png_bytes, content_type="image/png")

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp = self.client.post(
                    reverse("dashboard:setup"),
                    {
                        "institute_name": "AMBITION Government Job Academy",
                        "tagline": "Your Dream. Our Guidance.",
                        "descriptor": "Government Competitive Exam Preparation",
                        "logo": logo_file,
                        "location_label": "Main Road, Alipurduar, West Bengal",
                        "contact_phone": "+91 9832000111",
                        "contact_email": "contact@ambitionacademy.in",
                        "whatsapp_number": "919832000111",
                        "office_hours": "Mon-Sat 8AM-7PM",
                        "contact_verified": True,
                        "about_summary": "Official AMBITION academy overview.",
                    },
                )
                self.assertRedirects(resp, reverse("dashboard:setup"))
                site = SiteSetting.get_solo()
                self.assertTrue(site.has_logo)
                self.assertTrue(site.is_setup_completed)
                self.assertEqual(site.contact_email, "contact@ambitionacademy.in")
                home_resp = self.client.get(reverse("core:home"))
                self.assertContains(home_resp, site.logo.url)

                # Test each independent section on /dashboard/setup/
                fav_file = SimpleUploadedFile("ambition-favicon.ico", png_bytes, content_type="image/x-icon")
                r_brand = self.client.post(
                    reverse("dashboard:setup"),
                    {
                        "section": "branding",
                        "institute_name": "AMBITION Academy WB",
                        "tagline": "Success With Discipline.",
                        "descriptor": "Central & State Exam Coaching",
                        "favicon": fav_file,
                    },
                )
                self.assertRedirects(r_brand, reverse("dashboard:setup"))

                r_contact = self.client.post(
                    reverse("dashboard:setup"),
                    {
                        "section": "contact",
                        "contact_phone": "9832554433",
                        "contact_email": "helpdesk@ambitionacademy.in",
                        "whatsapp_number": "9832554433",
                        "location_label": "Cooch Behar, West Bengal",
                        "office_hours": "Mon-Sat 9AM-6PM",
                        "contact_verified": True,
                    },
                )
                self.assertRedirects(r_contact, reverse("dashboard:setup"))

                r_home = self.client.post(
                    reverse("dashboard:setup"),
                    {
                        "section": "homepage",
                        "hero_title": "Section Updated Hero Headline",
                        "hero_subtitle": "Section Updated Hero Subtitle",
                        "about_summary": "Section Updated Summary",
                        "about_mission": "Section Updated Mission",
                    },
                )
                self.assertRedirects(r_home, reverse("dashboard:setup"))

                r_social = self.client.post(
                    reverse("dashboard:setup"),
                    {
                        "section": "social",
                        "youtube_url": "https://youtube.com/@ambitionacademy",
                        "telegram_url": "https://t.me/ambitionacademy",
                        "facebook_url": "https://facebook.com/ambitionacademy",
                    },
                )
                self.assertRedirects(r_social, reverse("dashboard:setup"))

                site.refresh_from_db()
                self.assertEqual(site.whatsapp_number, "919832554433")
                self.assertTrue(bool(site.favicon))

                live_home = self.client.get(reverse("core:home"))
                self.assertContains(live_home, "AMBITION Academy WB")
                self.assertContains(live_home, "Section Updated Hero Headline")
                self.assertContains(live_home, "https://youtube.com/@ambitionacademy")
                self.assertContains(live_home, "https://wa.me/919832554433")

                live_contact = self.client.get(reverse("core:contact"))
                self.assertContains(live_contact, "https://t.me/ambitionacademy")
                self.assertContains(live_contact, "helpdesk@ambitionacademy.in")
                self.assertContains(live_contact, "Mon-Sat 9AM-6PM")

                live_about = self.client.get(reverse("core:about"))
                self.assertContains(live_about, "Section Updated Mission")
                self.assertContains(live_about, "Mon-Sat 9AM-6PM")
