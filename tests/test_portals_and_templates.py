"""Smoke tests verifying every Student Portal, Faculty Portal, and Admin Dashboard view renders without errors."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from academics.models import Batch
from accounts.models import User
from core.models import SiteSetting
from courses.models import Course
from payments.models import PaymentRecord
from students.models import Enrolment, StudentProfile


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
            reverse("students:purchase_courses"),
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

    def test_student_course_purchase_online_and_desk_flow(self):
        from decimal import Decimal

        u = User.objects.create_user(
            email="buyer.student@ambition.test",
            password="StrongPassword!2026",
            full_name="Arnab Paul",
            mobile_number="9830012345",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=u, full_name="Arnab Paul", mobile="9830012345")
        course = Course.objects.filter(is_published=True, is_active=True).first()
        course.fee = Decimal("4500.00")
        course.save(update_fields=["fee", "updated_at"])

        self.client.post(
            reverse("accounts:login"),
            {"email": u.email, "password": "StrongPassword!2026"},
        )
        page = self.client.get(reverse("students:purchase_courses"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, escape(course.title))
        # Logged-in student navbar shows single Portal button and hides other portal/login buttons
        self.assertNotContains(page, "Admin &amp; Faculty Login")
        self.assertNotContains(page, 'href="/dashboard/"')

        # 1. Choosing desk mode (without online payment) creates PENDING enrolment & PENDING payment only
        desk_resp = self.client.post(
            reverse("students:purchase_courses"),
            {"course_id": course.id, "purchase_mode": "desk"},
            follow=True,
        )
        self.assertEqual(desk_resp.status_code, 200)
        self.assertContains(desk_resp, "Institute Desk")
        enr = Enrolment.objects.get(student=profile, course=course)
        self.assertEqual(enr.status, Enrolment.Status.PENDING)
        pr_pending = PaymentRecord.objects.get(student=profile, course=course)
        self.assertEqual(pr_pending.status, PaymentRecord.Status.PENDING)
        self.assertEqual(pr_pending.amount_paid, Decimal("0.00"))

        # 2. Online purchase without a valid UTR/Reference ID does NOT proceed
        bad_online = self.client.post(
            reverse("students:purchase_courses"),
            {
                "course_id": course.id,
                "purchase_mode": "online",
                "payment_method": PaymentRecord.Method.GOOGLE_PAY,
                "payment_reference": "12",
            },
            follow=True,
        )
        self.assertEqual(bad_online.status_code, 200)
        enr.refresh_from_db()
        self.assertEqual(enr.status, Enrolment.Status.PENDING)

        # 3. Submitting a valid UTR keeps Enrolment & Payment PENDING verification (1-2 working days, NO direct instant enrolment)
        ok_online = self.client.post(
            reverse("students:purchase_courses"),
            {
                "course_id": course.id,
                "purchase_mode": "online",
                "payment_method": PaymentRecord.Method.GOOGLE_PAY,
                "payment_reference": "UTR2026123456",
            },
            follow=True,
        )
        self.assertEqual(ok_online.status_code, 200)
        self.assertContains(ok_online, "UTR2026123456")
        self.assertContains(ok_online, "working days")
        enr.refresh_from_db()
        pr_pending.refresh_from_db()
        self.assertEqual(enr.status, Enrolment.Status.PENDING)
        self.assertEqual(pr_pending.status, PaymentRecord.Status.PENDING)
        self.assertEqual(pr_pending.amount_paid, Decimal("0.00"))
        self.assertEqual(pr_pending.payment_reference, "UTR2026123456")

        # 4. Razorpay returns 503 if explicitly disabled, and verifies live HMAC signatures when enabled
        from payments.razorpay_service import is_razorpay_active, verify_razorpay_signature
        import hashlib, hmac as hmac_mod

        with override_settings(RAZORPAY_ENABLED=False):
            self.assertFalse(is_razorpay_active())
            rzp_resp = self.client.post(reverse("students:razorpay_callback"), {})
            self.assertEqual(rzp_resp.status_code, 503)
            self.assertFalse(verify_razorpay_signature("order_1", "pay_1", "bad_sig"))
        with override_settings(RAZORPAY_ENABLED=True, RAZORPAY_KEY_ID="rzp_test_key", RAZORPAY_KEY_SECRET="rzp_secret_abc"):
            self.assertTrue(is_razorpay_active())
            sig = hmac_mod.new(b"rzp_secret_abc", b"order_1|pay_1", hashlib.sha256).hexdigest()
            self.assertTrue(verify_razorpay_signature("order_1", "pay_1", sig))

        # 5. Admin verifies the UTR in Payments Console & activates Enrolment
        admin_client = Client()
        admin_user = User.objects.get(email="admin@ambition.demo")
        admin_client.force_login(admin_user)
        admin_pay_page = admin_client.get(reverse("dashboard:payments"))
        self.assertContains(admin_pay_page, "UTR2026123456")
        verify_resp = admin_client.post(
            reverse("dashboard:payments"),
            {"action": "verify_activate_purchase", "payment_id": pr_pending.id},
            follow=True,
        )
        self.assertEqual(verify_resp.status_code, 200)
        enr.refresh_from_db()
        pr_pending.refresh_from_db()
        self.assertEqual(enr.status, Enrolment.Status.ACTIVE)
        self.assertEqual(pr_pending.status, PaymentRecord.Status.PAID)
        self.assertEqual(pr_pending.amount_paid, Decimal("4500.00"))
        self.assertContains(self.client.get(reverse("students:courses")), escape(course.title))
        self.assertContains(self.client.get(reverse("students:payments")), pr_pending.receipt_number)

    def test_deactivated_student_delete_option(self):
        from decimal import Decimal

        admin_user = User.objects.get(email="admin@ambition.demo")
        self.client.force_login(admin_user)

        stu_user = User.objects.create_user(
            email="inactive.delete@ambition.test",
            password="StrongPassword!2026",
            full_name="Delete Candidate",
            mobile_number="9830099887",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(
            user=stu_user,
            full_name="Delete Candidate",
            mobile="9830099887",
            is_active=True,
        )
        course = Course.objects.filter(is_published=True, is_active=True).first()
        enr = Enrolment.objects.create(student=profile, course=course, status=Enrolment.Status.ACTIVE)
        PaymentRecord.objects.create(
            student=profile,
            enrolment=enr,
            course=course,
            total_fee=Decimal("1000.00"),
            amount_paid=Decimal("1000.00"),
            status=PaymentRecord.Status.PAID,
        )

        # Active student cannot be deleted directly & does not show delete_student action button
        list_active = self.client.get(reverse("dashboard:students"), {"q": "Delete Candidate"})
        self.assertEqual(list_active.status_code, 200)
        self.assertNotContains(list_active, 'value="delete_student"')
        blocked = self.client.post(
            reverse("dashboard:students"),
            {"action": "delete_student", "student_id": profile.id},
            follow=True,
        )
        self.assertContains(blocked, "Deactivate")
        self.assertTrue(StudentProfile.objects.filter(pk=profile.id).exists())

        # Deactivate the student -> Delete button now appears
        self.client.post(
            reverse("dashboard:students"),
            {"action": "toggle_active", "student_id": profile.id},
        )
        profile.refresh_from_db()
        self.assertFalse(profile.is_active)

        list_inactive = self.client.get(reverse("dashboard:students"), {"q": "Delete Candidate"})
        self.assertContains(list_inactive, 'value="delete_student"')

        # Delete the deactivated student (including PROTECT-linked payments and user account)
        del_resp = self.client.post(
            reverse("dashboard:students"),
            {"action": "delete_student", "student_id": profile.id},
            follow=True,
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(StudentProfile.objects.filter(pk=profile.id).exists())
        self.assertFalse(User.objects.filter(pk=stu_user.id).exists())
        self.assertFalse(PaymentRecord.objects.filter(student_id=profile.id).exists())

    def test_student_razorpay_admission_and_25th_generated_bills_one_by_one(self):
        from datetime import date
        from decimal import Decimal
        from payments.models import MonthlyFeeSchedule
        from payments.services import auto_generate_monthly_bills_as_of

        # Admin sets Admission Fee, Monthly Fee & Billing Start Date in Settings
        admin_user = User.objects.get(email="admin@ambition.demo")
        admin_client = Client()
        admin_client.force_login(admin_user)
        admin_client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_fees",
                "default_admission_fee": "1500.00",
                "default_monthly_fee": "800.00",
                "billing_start_date": "2026-12-10",
            },
        )
        site = SiteSetting.get_solo()
        self.assertEqual(site.billing_start_date, date(2026, 12, 10))

        u = User.objects.create_user(
            email="rzp.student@ambition.test",
            password="StrongPassword!2026",
            full_name="Sourav Mondal",
            mobile_number="9830077665",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=u, full_name="Sourav Mondal", mobile="9830077665")
        course = Course.objects.filter(is_published=True, is_active=True).first()

        self.client.post(
            reverse("accounts:login"),
            {"email": u.email, "password": "StrongPassword!2026"},
        )

        # No advance/monthly duration picker exists on purchase or payments pages
        purchase_page = self.client.get(reverse("students:purchase_courses"))
        self.assertNotContains(purchase_page, 'name="advance_months"')

        # 1. First-time Admission online via Razorpay charges Admin's Admission Fee (INR 1500.00)
        adm_order = self.client.post(
            reverse("students:razorpay_admission_order"),
            {"course_id": course.id},
        )
        self.assertEqual(adm_order.status_code, 200)
        adm_data = adm_order.json()
        self.assertEqual(adm_data["amount_inr"], "1500.00")
        self.assertEqual(adm_data["amount"], 150000)

        # Bad signature rejected
        bad_cb = self.client.post(
            reverse("students:razorpay_callback"),
            {
                "razorpay_order_id": adm_data["order_id"],
                "razorpay_payment_id": adm_data["sandbox_payment_id"],
                "razorpay_signature": "forged_signature",
            },
        )
        self.assertEqual(bad_cb.status_code, 400)
        self.assertFalse(Enrolment.objects.filter(student=profile, course=course, status=Enrolment.Status.ACTIVE).exists())

        # Valid Razorpay signature activates Enrolment + records PAID Admission Fee
        ok_cb = self.client.post(
            reverse("students:razorpay_callback"),
            {
                "razorpay_order_id": adm_data["order_id"],
                "razorpay_payment_id": adm_data["sandbox_payment_id"],
                "razorpay_signature": adm_data["sandbox_signature"],
            },
        )
        self.assertEqual(ok_cb.status_code, 200)
        enr = Enrolment.objects.get(student=profile, course=course, status=Enrolment.Status.ACTIVE)
        Enrolment.objects.filter(pk=enr.id).update(enrolled_at=date(2026, 12, 1))
        adm_pr = PaymentRecord.objects.get(student=profile, course=course, payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE)
        self.assertEqual(adm_pr.status, PaymentRecord.Status.PAID)
        self.assertEqual(adm_pr.amount_paid, Decimal("1500.00"))
        self.assertEqual(adm_pr.payment_method, PaymentRecord.Method.RAZORPAY)

        # 2. Automatic bill generation starts ONLY on the 25th of months after billing_start_date (2026-12-10)
        res_before = auto_generate_monthly_bills_as_of(ref_date=date(2026, 12, 24), student=profile)
        self.assertEqual(res_before["created"], 0)
        self.assertEqual(MonthlyFeeSchedule.objects.filter(student=profile, course=course).count(), 0)

        res_dec = auto_generate_monthly_bills_as_of(ref_date=date(2026, 12, 25), student=profile)
        self.assertEqual(res_dec["created"], 1)
        dec_bill = MonthlyFeeSchedule.objects.get(student=profile, course=course, billing_year=2026, billing_month=12)
        self.assertEqual(dec_bill.fee_amount, Decimal("800.00"))
        self.assertEqual(dec_bill.status, MonthlyFeeSchedule.Status.PENDING)
        self.assertEqual(dec_bill.window_start_date, date(2026, 12, 25))

        res_jan = auto_generate_monthly_bills_as_of(ref_date=date(2027, 1, 25), student=profile)
        self.assertEqual(res_jan["created"], 1)
        jan_bill = MonthlyFeeSchedule.objects.get(student=profile, course=course, billing_year=2027, billing_month=1)
        self.assertEqual(jan_bill.status, MonthlyFeeSchedule.Status.PENDING)

        # Student Payments page lists generated bills one by one without freeform advance picker
        stu_pay = self.client.get(reverse("students:payments"))
        self.assertEqual(stu_pay.status_code, 200)
        self.assertNotContains(stu_pay, "rzpMonthlyPayForm")
        self.assertContains(stu_pay, "Dec 2026")
        self.assertContains(stu_pay, "Jan 2027")

        # 3. Student clears Bill #1 (Dec 2026) online via Razorpay
        due_order = self.client.post(
            reverse("students:razorpay_due_order"),
            {"schedule_id": dec_bill.id},
        )
        self.assertEqual(due_order.status_code, 200)
        due_data = due_order.json()
        self.assertEqual(due_data["amount_inr"], "800.00")

        due_cb = self.client.post(
            reverse("students:razorpay_callback"),
            {
                "razorpay_order_id": due_data["order_id"],
                "razorpay_payment_id": due_data["sandbox_payment_id"],
                "razorpay_signature": due_data["sandbox_signature"],
            },
        )
        self.assertEqual(due_cb.status_code, 200)
        dec_bill.refresh_from_db()
        jan_bill.refresh_from_db()
        self.assertEqual(dec_bill.status, MonthlyFeeSchedule.Status.PAID)
        self.assertEqual(jan_bill.status, MonthlyFeeSchedule.Status.PENDING)

        # 4. Admin clears Bill #2 (Jan 2027) at Institute Desk (one by one)
        desk_clear = admin_client.post(
            reverse("dashboard:payments"),
            {
                "action": "clear_single_due_desk",
                "schedule_id": jan_bill.id,
                "payment_method": PaymentRecord.Method.CASH,
            },
            follow=True,
        )
        self.assertEqual(desk_clear.status_code, 200)
        jan_bill.refresh_from_db()
        self.assertEqual(jan_bill.status, MonthlyFeeSchedule.Status.PAID)
        self.assertContains(self.client.get(reverse("students:payments")), "Online (Razorpay)")

    def test_admin_razorpay_bank_config_webhook_and_admin_notifications(self):
        import hashlib
        import hmac as hmac_mod
        import json
        from datetime import date
        from decimal import Decimal

        from notifications.models import NotificationLog
        from payments.models import MonthlyFeeSchedule
        from payments.razorpay_service import get_razorpay_config

        admin_user = User.objects.get(email="admin@ambition.demo")
        self.client.force_login(admin_user)

        # 1. Admin configures Razorpay API credentials + Settlement Bank details directly in UI
        save_resp = self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_razorpay",
                "razorpay_enabled": True,
                "razorpay_key_id": "rzp_test_merchant99",
                "razorpay_key_secret": "rzp_secret_key_99",
                "razorpay_webhook_secret": "whsec_ambition_2026",
                "razorpay_account_label": "AMBITION Government Job Academy",
                "settlement_bank_name": "State Bank of India",
                "settlement_account_masked": "309876549012",
                "settlement_ifsc": "sbin0001234",
                "settlement_upi_id": "ambitionacademy@sbi",
            },
            follow=True,
        )
        self.assertEqual(save_resp.status_code, 200)
        cfg = get_razorpay_config()
        self.assertTrue(cfg["has_live_keys"])
        self.assertEqual(cfg["key_id"], "rzp_test_merchant99")
        self.assertEqual(cfg["account_masked"], "XXXX9012")
        self.assertEqual(cfg["ifsc"], "SBIN0001234")

        # Re-saving without re-typing secret preserves previously saved secret
        self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_razorpay",
                "razorpay_enabled": True,
                "razorpay_key_id": "rzp_test_merchant99",
                "razorpay_key_secret": "",
                "razorpay_webhook_secret": "",
                "razorpay_account_label": "AMBITION Government Job Academy",
                "settlement_bank_name": "State Bank of India",
                "settlement_account_masked": "XXXX9012",
                "settlement_ifsc": "SBIN0001234",
                "settlement_upi_id": "ambitionacademy@sbi",
            },
        )
        self.assertEqual(get_razorpay_config()["key_secret"], "rzp_secret_key_99")

        # Admin Dashboard & Payments pages reflect connected bank & live status
        self.assertContains(self.client.get(reverse("dashboard:payments")), "XXXX9012")
        self.assertContains(self.client.get(reverse("dashboard:home")), "State Bank of India")

        # 2. Razorpay Webhook verifies signature & settles generated bill + notifies Admin immediately
        stu_user = User.objects.create_user(
            email="webhook.stu@ambition.test",
            password="StrongPassword!2026",
            full_name="Anirban Das",
            mobile_number="9830066554",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=stu_user, full_name="Anirban Das", mobile="9830066554")
        course = Course.objects.filter(is_published=True, is_active=True).first()
        enr = Enrolment.objects.create(student=profile, course=course, status=Enrolment.Status.ACTIVE)
        sched = MonthlyFeeSchedule.objects.create(
            student=profile,
            course=course,
            enrolment=enr,
            billing_year=2026,
            billing_month=12,
            fee_amount=Decimal("900.00"),
            window_start_date=date(2026, 12, 25),
            due_date=date(2027, 1, 7),
        )

        wh_payload = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_live_wh_1001",
                            "order_id": "order_live_wh_1001",
                            "amount": 90000,
                            "method": "upi",
                            "vpa": "anirban@okaxis",
                            "notes": {
                                "student_code": profile.student_code,
                                "schedule_id": str(sched.id),
                            },
                        }
                    }
                },
            }
        ).encode("utf-8")

        wh_url = reverse("payments:razorpay_webhook")
        # Invalid signature rejected (400)
        bad_wh = self.client.post(wh_url, data=wh_payload, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE="invalid")
        self.assertEqual(bad_wh.status_code, 400)

        # Valid HMAC signature processes bill & alerts Admin
        valid_sig = hmac_mod.new(b"whsec_ambition_2026", wh_payload, hashlib.sha256).hexdigest()
        ok_wh = self.client.post(wh_url, data=wh_payload, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=valid_sig)
        self.assertEqual(ok_wh.status_code, 200)
        self.assertEqual(ok_wh.json()["status"], "processed")

        sched.refresh_from_db()
        self.assertEqual(sched.status, MonthlyFeeSchedule.Status.PAID)
        pr = PaymentRecord.objects.get(payment_reference="pay_live_wh_1001")
        self.assertEqual(pr.amount_paid, Decimal("900.00"))
        self.assertEqual(pr.payment_method, PaymentRecord.Method.RAZORPAY)
        self.assertIn("anirban@okaxis", pr.notes)

        # Immediate Admin NotificationLog created with settlement bank info
        admin_alert = NotificationLog.objects.filter(
            recipient_user=admin_user,
            provider_name="razorpay",
            provider_message_id="pay_live_wh_1001",
        ).first()
        self.assertIsNotNone(admin_alert)
        self.assertIn("XXXX9012", admin_alert.message_body)

        # Idempotent replay protection
        replay_wh = self.client.post(wh_url, data=wh_payload, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=valid_sig)
        self.assertEqual(replay_wh.status_code, 200)
        self.assertEqual(replay_wh.json()["status"], "already_processed")

    def test_admin_payment_method_switches(self):
        from datetime import date
        from decimal import Decimal
        from payments.models import MonthlyFeeSchedule
        from payments.razorpay_service import is_razorpay_active
        from payments.services import get_enabled_payment_methods, is_payment_method_enabled

        admin_user = User.objects.get(email="admin@ambition.demo")
        self.client.force_login(admin_user)

        # Verify payment switches reside in Admin Settings, and Payments page only links there
        settings_page = self.client.get(reverse("dashboard:settings"))
        self.assertContains(settings_page, 'id="payment-switches"')
        self.assertContains(settings_page, 'name="enable_google_pay"')
        payments_page = self.client.get(reverse("dashboard:payments"))
        self.assertContains(payments_page, "#payment-switches")
        self.assertNotContains(payments_page, 'value="save_payment_switches"')

        # 1. Admin turns OFF Razorpay and Google Pay, keeping PhonePe, UPI, Bank Transfer, Cash, Cheque ON from Settings
        sw_resp = self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_payment_switches",
                # razorpay_enabled omitted -> False
                # enable_google_pay omitted -> False
                "enable_phonepe": "on",
                "enable_upi": "on",
                "enable_bank_transfer": "on",
                "enable_cash": "on",
                "enable_cheque": "on",
            },
            follow=True,
        )
        self.assertEqual(sw_resp.status_code, 200)
        self.assertFalse(is_razorpay_active())
        self.assertFalse(is_payment_method_enabled(PaymentRecord.Method.RAZORPAY))
        self.assertFalse(is_payment_method_enabled(PaymentRecord.Method.GOOGLE_PAY))
        self.assertTrue(is_payment_method_enabled(PaymentRecord.Method.PHONEPE))
        self.assertTrue(is_payment_method_enabled(PaymentRecord.Method.CASH))

        enabled_vals = {m[0] for m in get_enabled_payment_methods()}
        self.assertNotIn(PaymentRecord.Method.RAZORPAY, enabled_vals)
        self.assertNotIn(PaymentRecord.Method.GOOGLE_PAY, enabled_vals)
        self.assertIn(PaymentRecord.Method.PHONEPE, enabled_vals)

        # Disabled Google Pay cannot be used to clear a due at Desk
        course = Course.objects.filter(is_published=True, is_active=True).first()
        course.fee = Decimal("3000.00")
        course.save(update_fields=["fee", "updated_at"])
        stu_user = User.objects.create_user(
            email="switch.stu@ambition.test",
            password="StrongPassword!2026",
            full_name="Switch Tester",
            mobile_number="9830011999",
            role=User.Role.STUDENT,
        )
        profile = StudentProfile.objects.create(user=stu_user, full_name="Switch Tester", mobile="9830011999")
        sched = MonthlyFeeSchedule.objects.create(
            student=profile,
            course=course,
            billing_year=2026,
            billing_month=12,
            fee_amount=Decimal("600.00"),
            window_start_date=date(2026, 12, 25),
            due_date=date(2027, 1, 7),
        )
        desk_blocked = self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "clear_single_due_desk",
                "schedule_id": sched.id,
                "payment_method": PaymentRecord.Method.GOOGLE_PAY,
            },
            follow=True,
        )
        self.assertContains(desk_blocked, "disabled")
        sched.refresh_from_db()
        self.assertEqual(sched.status, MonthlyFeeSchedule.Status.PENDING)

        # 2. Student Portal hides Razorpay & Google Pay while they are switched OFF, and rejects disabled endpoints
        stu_client = Client()
        stu_client.post(
            reverse("accounts:login"),
            {"email": stu_user.email, "password": "StrongPassword!2026"},
        )
        purchase_html = stu_client.get(reverse("students:purchase_courses"))
        self.assertNotContains(purchase_html, "data-rzp-trigger")
        self.assertNotContains(purchase_html, 'value="google_pay"')
        self.assertContains(purchase_html, 'value="phonepe"')

        # Submitting disabled Razorpay order or Google Pay manual UTR is blocked
        self.assertEqual(
            stu_client.post(reverse("students:razorpay_admission_order"), {"course_id": course.id}).status_code,
            503,
        )
        stu_client.post(
            reverse("students:purchase_courses"),
            {
                "course_id": course.id,
                "purchase_mode": "online",
                "payment_method": PaymentRecord.Method.GOOGLE_PAY,
                "payment_reference": "UTR998877",
            },
        )
        self.assertFalse(Enrolment.objects.filter(student=profile, course=course).exists())

        # 3. Admin switches Razorpay & Google Pay back ON -> immediately active again
        self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_payment_switches",
                "razorpay_enabled": "on",
                "enable_google_pay": "on",
                "enable_phonepe": "on",
                "enable_upi": "on",
                "enable_bank_transfer": "on",
                "enable_cash": "on",
                "enable_cheque": "on",
            },
        )
        self.assertTrue(is_razorpay_active())
        self.assertTrue(is_payment_method_enabled(PaymentRecord.Method.GOOGLE_PAY))
        purchase_restored = stu_client.get(reverse("students:purchase_courses"))
        self.assertContains(purchase_restored, "data-rzp-trigger")
        self.assertContains(purchase_restored, 'value="google_pay"')
