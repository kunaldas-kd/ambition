"""Tests for student registration, authentication, and strict role-based access control."""
from django.conf import settings
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User
from students.models import StudentProfile


class AuthAndRoleControlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()

    def test_student_registration_and_login_flow(self):
        # Student registration form asks personal details only (no course_interest)
        reg_get = self.client.get(reverse("accounts:register"))
        self.assertEqual(reg_get.status_code, 200)
        self.assertNotIn("course_interest", reg_get.context["form"].fields)

        resp = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Kiran Das",
                "email": "kiran@example.com",
                "mobile_number": "9830011223",
                "password": "StrongPassword!2026",
                "confirm_password": "StrongPassword!2026",
                "privacy_acknowledged": True,
                "marketing_opt_in": False,
            },
        )
        self.assertRedirects(resp, reverse("students:dashboard"))
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertEqual(resp.cookies["sessionid"]["expires"], "")
        self.assertEqual(resp.cookies["sessionid"]["max-age"], "")
        user = User.objects.get(email="kiran@example.com")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertTrue(hasattr(user, "student_profile"))
        self.assertTrue(user.marketing_consents.filter(opted_out=True).exists())

        # Logout and invalid login check
        self.client.post(reverse("accounts:logout"))
        bad_login = self.client.post(reverse("accounts:login"), {"email": "kiran@example.com", "password": "wrong"})
        self.assertEqual(bad_login.status_code, 200)
        self.assertContains(bad_login, "Invalid email address or password")

        # Root shortcuts /login/, /register/, /admin/ work
        self.assertRedirects(self.client.get("/login/"), reverse("accounts:login"))
        self.assertRedirects(self.client.get("/register/"), reverse("accounts:register"))
        self.assertRedirects(self.client.get("/admin/", follow=True), f"{reverse('accounts:admin_login')}?next={reverse('dashboard:home')}")

    def test_cross_portal_login_isolation(self):
        pw = "AmbitionDemo@2026"

        # 1. Student CANNOT log in via unified Admin & Faculty Portal
        resp_stu_admin = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "student@ambition.demo", "password": pw},
        )
        self.assertEqual(resp_stu_admin.status_code, 403)
        self.assertContains(resp_stu_admin, "Student accounts cannot log in through the Admin &amp; Faculty Portal", status_code=403)
        self.assertFalse(resp_stu_admin.wsgi_request.user.is_authenticated)

        # GET /accounts/faculty-login/ redirects to unified Admin & Faculty login
        self.assertRedirects(self.client.get(reverse("accounts:faculty_login")), reverse("accounts:admin_login"))

        # 2. Admin / Super Admin / Content / Marketing / Faculty CANNOT log in via Student Portal
        for staff_email in [
            "owner@ambition.demo",
            "admin@ambition.demo",
            "content@ambition.demo",
            "marketing@ambition.demo",
            "faculty@ambition.demo",
        ]:
            resp = self.client.post(
                reverse("accounts:login"),
                {"email": staff_email, "password": pw},
            )
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {staff_email} on student login")
            self.assertFalse(resp.wsgi_request.user.is_authenticated)

        # 3. Valid portal logins succeed in parallel in the same browser without blocking other portals
        ok_student = self.client.post(
            reverse("accounts:login"),
            {"email": "student@ambition.demo", "password": pw},
        )
        self.assertRedirects(ok_student, reverse("students:dashboard"))
        self.assertEqual(self.client.get(reverse("accounts:admin_login")).status_code, 200)

        ok_admin = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "admin@ambition.demo", "password": pw},
        )
        self.assertRedirects(ok_admin, reverse("dashboard:home"))
        self.assertEqual(self.client.get(reverse("students:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

        ok_faculty = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "faculty@ambition.demo", "password": pw},
        )
        self.assertRedirects(ok_faculty, reverse("faculty:dashboard"))
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("students:dashboard")).status_code, 200)

    def test_role_based_access_enforcement(self):
        student = User.objects.get(email="student@ambition.demo")
        content_mgr = User.objects.get(email="content@ambition.demo")
        marketing_mgr = User.objects.get(email="marketing@ambition.demo")
        faculty = User.objects.get(email="faculty@ambition.demo")
        owner = User.objects.get(email="owner@ambition.demo")

        # Student cannot access Admin Dashboard or Faculty Dashboard
        self.client.force_login(student)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 403)
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 403)

        # Content Manager can access courses/syllabus, NOT students/payments/marketing
        self.client.force_login(content_mgr)
        self.assertEqual(self.client.get(reverse("dashboard:courses")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:syllabus")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:students")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:payments")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:marketing")).status_code, 403)

        # Marketing Manager can access marketing & reports, NOT private students/payments/reminders
        self.client.force_login(marketing_mgr)
        self.assertEqual(self.client.get(reverse("dashboard:marketing")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:students")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:payments")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:reminders")).status_code, 403)

        # Faculty can access Faculty Portal, NOT Admin Console
        self.client.force_login(faculty)
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 403)

        # Super Admin can access everything
        self.client.force_login(owner)
        for route in ["dashboard:home", "dashboard:students", "dashboard:courses", "dashboard:syllabus", "dashboard:reminders", "dashboard:marketing", "dashboard:payments", "dashboard:reports", "dashboard:settings"]:
            self.assertEqual(self.client.get(reverse(route)).status_code, 200, f"Owner failed {route}")

    def test_unified_admin_faculty_login_and_limited_faculty_access(self):
        from academics.models import Batch
        from courses.models import Category, Course

        pw = "AmbitionDemo@2026"

        # 1. Unified Admin & Faculty Login is in the footer (not the top navbar)
        home_html = self.client.get(reverse("core:home"))
        self.assertContains(home_html, "Admin &amp; Faculty Login")
        self.assertNotContains(home_html, "Admin / Faculty")
        self.assertNotContains(home_html, reverse("accounts:faculty_login"))

        login_page = self.client.get(reverse("accounts:admin_login"))
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, "Admin &amp; Faculty Login")
        self.assertRedirects(self.client.get(reverse("accounts:faculty_login")), reverse("accounts:admin_login"))

        # 2. Student CANNOT sign in via unified Admin & Faculty Login (403)
        resp_stu = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "student@ambition.demo", "password": pw},
        )
        self.assertEqual(resp_stu.status_code, 403)
        self.assertFalse(resp_stu.wsgi_request.user.is_authenticated)

        # 3. Faculty user logs in through the unified Admin & Faculty Login -> routed to Faculty Portal ONLY (limited access)
        ok_fac = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "faculty@ambition.demo", "password": pw},
        )
        self.assertRedirects(ok_fac, reverse("faculty:dashboard"))
        fac_dash = self.client.get(reverse("faculty:dashboard"))
        self.assertEqual(fac_dash.status_code, 200)
        self.assertNotContains(fac_dash, "Open Administration Dashboard")

        # Limited access: Faculty cannot open Admin Console routes or Student Portal
        for restricted in [
            reverse("dashboard:home"),
            reverse("dashboard:students"),
            reverse("dashboard:payments"),
            reverse("dashboard:settings"),
            reverse("students:dashboard"),
        ]:
            self.assertEqual(self.client.get(restricted).status_code, 403, f"Faculty should be blocked from {restricted}")

        # Faculty cannot view/manage an unassigned batch
        cat = Category.objects.first()
        other_course = Course.objects.create(category=cat, title="Other Unassigned Course", code="OTH-101")
        other_batch = Batch.objects.create(
            course=other_course,
            name="Unassigned Batch",
            code="OTH-B1",
            timing_label="Sun 10 AM",
            start_date="2026-06-01",
        )
        self.assertEqual(
            self.client.get(reverse("faculty:batch_detail", args=[other_batch.id])).status_code,
            403,
        )
        self.client.post(reverse("accounts:logout"))

        # 4. Admin logs in through the SAME unified Admin & Faculty Login -> routed to Admin Dashboard
        self.assertEqual(self.client.get(reverse("accounts:admin_register")).status_code, 200)
        ok_admin = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "admin@ambition.demo", "password": pw},
        )
        self.assertRedirects(ok_admin, reverse("dashboard:home"))
        # Admin Portal & Faculty Portal stay cleanly isolated by role
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 403)

    def test_admin_desk_registration_does_not_auto_login_and_requires_admin_logout_first(self):
        from faculty.models import FacultyProfile

        pw = "AmbitionDemo@2026"
        # Admin signs in at their computer/desk
        self.client.post(
            reverse("accounts:admin_login"),
            {"email": "admin@ambition.demo", "password": pw},
        )

        # 1. Admin creates a Student from Desk -> Admin remains logged in; Student is NOT logged in
        resp_stu = self.client.post(
            reverse("dashboard:students"),
            {
                "action": "create_student",
                "full_name": "Arjun Mondal",
                "email": "arjun.mondal@example.com",
                "mobile": "9832111222",
                "password": "StudentPass!2026",
            },
        )
        self.assertRedirects(resp_stu, reverse("dashboard:students"))
        self.assertTrue(StudentProfile.objects.filter(user__email="arjun.mondal@example.com").exists())
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

        # 2. Admin creates a Faculty member from Desk -> Admin remains logged in; Faculty is NOT logged in
        resp_fac = self.client.post(
            reverse("dashboard:faculty"),
            {
                "access_option": FacultyProfile.AccessOption.STAFF_FACULTY,
                "account_email": "suman.teacher@ambition.in",
                "account_password": "TeacherPass!2026",
                "name": "Prof. Suman Ghosh",
                "subject": "Reasoning",
                "qualification": "M.Sc.",
                "is_verified": True,
                "is_published": True,
            },
        )
        self.assertRedirects(resp_fac, reverse("dashboard:faculty"))
        self.assertTrue(User.objects.filter(email="suman.teacher@ambition.in", role=User.Role.FACULTY).exists())
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

        # Admin Desk creation does not auto-login created Student/Faculty into those portals
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("students:dashboard")).status_code, 403)

        # 3. While Admin remains logged in on the same browser, Student, Faculty & Student registration work in parallel
        reg_while_admin = self.client.get(reverse("accounts:register"))
        self.assertEqual(reg_while_admin.status_code, 200)

        ok_stu = self.client.post(
            reverse("accounts:login"),
            {"email": "arjun.mondal@example.com", "password": "StudentPass!2026"},
        )
        self.assertRedirects(ok_stu, reverse("students:dashboard"))

        ok_fac = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "suman.teacher@ambition.in", "password": "TeacherPass!2026"},
        )
        self.assertRedirects(ok_fac, reverse("faculty:dashboard"))

        # All three portals are accessible simultaneously in the same browser session
        dash_admin = self.client.get(reverse("dashboard:home"))
        dash_fac = self.client.get(reverse("faculty:dashboard"))
        dash_stu = self.client.get(reverse("students:dashboard"))
        self.assertEqual(dash_admin.status_code, 200)
        self.assertEqual(dash_fac.status_code, 200)
        self.assertEqual(dash_stu.status_code, 200)
        self.assertEqual(dash_admin.wsgi_request.user.email, "admin@ambition.demo")
        self.assertEqual(dash_fac.wsgi_request.user.email, "suman.teacher@ambition.in")
        self.assertEqual(dash_stu.wsgi_request.user.email, "arjun.mondal@example.com")
        # Each portal renders ONLY its own single button in navbar (no mixing of Admin/Faculty/Student buttons)
        self.assertNotContains(dash_stu, 'href="/dashboard/"')
        self.assertNotContains(dash_stu, 'href="/faculty/dashboard/"')
        self.assertNotContains(dash_admin, 'href="/student/dashboard/"')
        self.assertNotContains(dash_fac, 'href="/dashboard/"')

        # Sub-pages inside each portal stay scoped cleanly across all 3 tabs
        self.assertEqual(self.client.get(reverse("students:purchase_courses")).status_code, 200)
        self.assertEqual(self.client.get(reverse("faculty:resources")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:payments")).status_code, 200)
        stu_payment = User.objects.get(email="arjun.mondal@example.com").student_profile.payments.first()
        if stu_payment:
            rcpt_resp = self.client.get(reverse("students:payment_receipt", args=[stu_payment.id]))
            self.assertEqual(rcpt_resp.status_code, 200)
            self.assertEqual(rcpt_resp.wsgi_request.user.email, "arjun.mondal@example.com")
            self.assertNotContains(rcpt_resp, 'href="/dashboard/"')

        # 4. Per-portal logout ends only Admin while Faculty and Student remain signed in
        logout_admin = self.client.post(
            reverse("accounts:logout"),
            {"portal": "admin", "next": reverse("accounts:admin_login")},
        )
        self.assertRedirects(logout_admin, reverse("accounts:admin_login"))
        self.assertIn(self.client.get(reverse("dashboard:home")).status_code, (302, 403))
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("students:dashboard")).status_code, 200)

        # Full logout without portal logs out all remaining active portals
        self.client.post(reverse("accounts:logout"))
        self.assertEqual(self.client.get(reverse("faculty:dashboard")).status_code, 302)
        self.assertEqual(self.client.get(reverse("students:dashboard")).status_code, 302)

    def test_admin_registration_disappears_once_institute_registered(self):
        # 1. Before any non-demo institute admin registers, Admin Login shows Admin Registration link
        login_before = self.client.get(reverse("accounts:admin_login"))
        self.assertEqual(login_before.status_code, 200)
        self.assertContains(login_before, "Admin Registration")
        self.assertEqual(self.client.get(reverse("accounts:admin_register")).status_code, 200)

        # 2. Register the institute once via /accounts/admin-register/
        resp_reg = self.client.post(
            reverse("accounts:admin_register"),
            {
                "full_name": "Main Institute Admin",
                "email": "principal@myinstitute.in",
                "mobile_number": "9832100001",
                "password": "AdminStrong!2026",
                "confirm_password": "AdminStrong!2026",
                "privacy_acknowledged": True,
            },
        )
        self.assertRedirects(resp_reg, reverse("dashboard:home"))
        self.client.post(reverse("accounts:logout"))

        # 3. Once institute is registered, Admin Registration disappears from Admin Login & /accounts/admin-register/ is closed (403)
        login_after = self.client.get(reverse("accounts:admin_login"))
        self.assertEqual(login_after.status_code, 200)
        self.assertNotContains(login_after, "Admin Registration")
        self.assertNotContains(login_after, "Register a new AMBITION administrator")

        reg_get_after = self.client.get(reverse("accounts:admin_register"))
        self.assertEqual(reg_get_after.status_code, 403)
        self.assertContains(reg_get_after, "Admin Registration Closed", status_code=403)

        reg_post_after = self.client.post(
            reverse("accounts:admin_register"),
            {
                "full_name": "Second Admin Attempt",
                "email": "second.admin@myinstitute.in",
                "mobile_number": "9832100002",
                "password": "AdminStrong!2026",
                "confirm_password": "AdminStrong!2026",
                "privacy_acknowledged": True,
            },
        )
        self.assertEqual(reg_post_after.status_code, 403)
        self.assertFalse(User.objects.filter(email="second.admin@myinstitute.in").exists())

    def test_faculty_creation_requires_mandatory_email_and_password(self):
        from faculty.models import FacultyProfile

        admin = User.objects.get(email="admin@ambition.demo")
        self.client.force_login(admin)

        # 1. Missing email -> rejected
        r_no_email = self.client.post(
            reverse("dashboard:faculty"),
            {
                "account_password": "FacultyPass!2026",
                "name": "No Email Teacher",
                "subject": "History",
                "qualification": "M.A.",
            },
        )
        self.assertEqual(r_no_email.status_code, 200)
        self.assertFalse(FacultyProfile.objects.filter(name="No Email Teacher").exists())

        # 2. Missing password on create -> rejected
        r_no_pw = self.client.post(
            reverse("dashboard:faculty"),
            {
                "account_email": "nopw.teacher@ambition.in",
                "name": "No Pw Teacher",
                "subject": "Polity",
                "qualification": "M.A.",
            },
        )
        self.assertEqual(r_no_pw.status_code, 200)
        self.assertFalse(FacultyProfile.objects.filter(name="No Pw Teacher").exists())

        # 3. Valid email + password -> creates FacultyProfile & FACULTY login user
        r_ok = self.client.post(
            reverse("dashboard:faculty"),
            {
                "account_email": "meera.sen@ambition.in",
                "account_password": "MeeraPass!2026",
                "name": "Prof. Meera Sen",
                "subject": "Geography",
                "qualification": "M.Sc.",
                "is_verified": True,
                "is_published": True,
            },
        )
        self.assertRedirects(r_ok, reverse("dashboard:faculty"))
        prof = FacultyProfile.objects.get(user__email="meera.sen@ambition.in")
        self.assertEqual(prof.user.role, User.Role.FACULTY)

        # 4. Editing existing faculty keeps password optional
        r_edit = self.client.post(
            reverse("dashboard:faculty"),
            {
                "instance_id": prof.id,
                "account_email": "meera.sen@ambition.in",
                "name": "Prof. Meera Sen Updated",
                "subject": "Indian Geography",
                "qualification": "Ph.D.",
                "is_verified": True,
                "is_published": True,
            },
        )
        self.assertRedirects(r_edit, reverse("dashboard:faculty"))

        # Faculty logs in with created email & password
        self.client.post(reverse("accounts:logout"))
        ok_login = self.client.post(
            reverse("accounts:admin_login"),
            {"email": "meera.sen@ambition.in", "password": "MeeraPass!2026"},
        )
        self.assertRedirects(ok_login, reverse("faculty:dashboard"))

