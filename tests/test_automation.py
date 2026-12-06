"""Tests for Automated Next-Day Class Reminders and Marketing Automation."""
from datetime import time, timedelta

from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from academics.models import Batch, ClassSession
from accounts.models import User
from core.models import Institution
from courses.models import Category, Course, Subject
from students.models import Enrolment, StudentProfile
from marketing.models import CampaignRecipient, CommunicationConsent, MarketingCampaign
from marketing.services import execute_campaign, resolve_campaign_consents
from notifications.models import NotificationLog, NotificationPreference, ReminderSetting
from notifications.services import retry_failed_notification, send_next_day_reminders
from notifications.tasks import dispatch_due_next_day_reminders


class AutomationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def test_next_day_reminder_matching_deduplication_and_simulation_honesty(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        student_user = User.objects.get(email="student@ambition.demo")
        pref = NotificationPreference.for_user(student_user)
        pref.class_reminder_sms = False
        pref.save()

        setting = ReminderSetting.get_solo()
        setting.send_in_app = True
        setting.send_email = True
        setting.send_whatsapp = True
        setting.send_sms = True
        setting.save()

        # First run
        summary1 = send_next_day_reminders(target_date=tomorrow, force=True)
        self.assertGreaterEqual(summary1["sessions"], 1)
        # In-App -> sent; Email -> locmem sent; WhatsApp -> simulated (no credentials!); SMS -> skipped_preference
        wa_log = NotificationLog.objects.filter(recipient_user=student_user, channel=NotificationLog.Channel.WHATSAPP).first()
        self.assertIsNotNone(wa_log)
        self.assertEqual(wa_log.status, NotificationLog.Status.SIMULATED)

        inapp_log = NotificationLog.objects.filter(recipient_user=student_user, channel=NotificationLog.Channel.IN_APP).first()
        self.assertIsNotNone(inapp_log)
        self.assertEqual(inapp_log.status, NotificationLog.Status.SENT)
        self.assertIn("AMBITION GOVERNMENT JOB ACADEMY", inapp_log.message_body)

        # Second run must prevent duplicates
        count_before = NotificationLog.objects.count()
        summary2 = send_next_day_reminders(target_date=tomorrow, force=True)
        self.assertGreaterEqual(summary2["skipped_duplicate"], 3)
        self.assertEqual(NotificationLog.objects.count(), count_before)

    def test_cancelled_session_not_reminded_and_retry_failed(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        ClassSession.objects.filter(session_date=tomorrow).update(status=ClassSession.Status.CANCELLED)
        summary = send_next_day_reminders(target_date=tomorrow, force=True)
        self.assertEqual(summary["sessions"], 0)

        # Failed notification retry
        student_user = User.objects.get(email="student@ambition.demo")
        failed_log = NotificationLog.objects.create(
            recipient_user=student_user,
            channel=NotificationLog.Channel.IN_APP,
            recipient_address=f"user:{student_user.id}",
            subject="Test Retry",
            message_body="Retry body",
            status=NotificationLog.Status.FAILED,
        )
        retried = retry_failed_notification(failed_log)
        self.assertEqual(retried.status, NotificationLog.Status.SENT)

    def test_celery_beat_dispatch_respects_enabled_flag(self):
        setting = ReminderSetting.get_solo()
        setting.is_enabled = False
        setting.save()
        res = dispatch_due_next_day_reminders()
        self.assertEqual(res, {"skipped": "disabled"})

    def test_marketing_consent_opt_out_and_duplicate_prevention(self):
        # Create two contacts: one opted in, one opted out
        opted_in = CommunicationConsent.objects.create(
            contact_name="Opted In Lead",
            email="optin@example.com",
            mobile_number="9811111111",
            allow_email=True,
            allow_whatsapp=True,
            opted_out=False,
        )
        opted_out = CommunicationConsent.objects.create(
            contact_name="Opted Out Lead",
            email="optout@example.com",
            mobile_number="9822222222",
            allow_email=True,
            allow_whatsapp=True,
            opted_out=True,
        )

        campaign = MarketingCampaign.objects.create(
            name="New Batch Launch Test",
            campaign_type=MarketingCampaign.CampaignType.NEW_BATCH_ADMISSION,
            audience_segment=MarketingCampaign.AudienceSegment.ALL_OPTED_IN,
            channel=MarketingCampaign.Channel.WHATSAPP,
            message_body="New RRB batch starts next Monday!",
        )

        eligible = resolve_campaign_consents(campaign)
        eligible_emails = [c.email for c in eligible]
        self.assertIn("optin@example.com", eligible_emails)
        self.assertNotIn("optout@example.com", eligible_emails)

        # Execute in simulation mode
        execute_campaign(campaign)
        self.assertTrue(campaign.is_simulation)
        self.assertEqual(campaign.status, MarketingCampaign.Status.SENT)
        self.assertFalse(CampaignRecipient.objects.filter(campaign=campaign, recipient_address="9822222222").exists())
        self.assertTrue(CampaignRecipient.objects.filter(campaign=campaign, recipient_address="9811111111", status=CampaignRecipient.Status.SIMULATED).exists())

        # Re-running same campaign must not create duplicate recipient records
        rec_count = campaign.recipients.count()
        execute_campaign(campaign)
        self.assertEqual(campaign.recipients.count(), rec_count)

        # Public opt-out endpoint works
        client = Client()
        resp = client.post(reverse("marketing:opt_out", args=[opted_in.unsubscribe_token]), {"action": "opt_out"})
        self.assertEqual(resp.status_code, 302)
        opted_in.refresh_from_db()
        self.assertTrue(opted_in.opted_out)
        self.assertFalse(opted_in.allow_whatsapp)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", ADMIN_REGISTRATION_CODE="SECRET2026")
    def test_admin_registration_sets_institution_sender_email_for_reminders_and_campaigns(self):
        client = Client()

        # Wrong invite code rejected when ADMIN_REGISTRATION_CODE is configured
        resp_bad = client.post(
            reverse("accounts:admin_register"),
            {
                "full_name": "Ananya Sen",
                "email": "ananya.admin@ambitionacademy.test",
                "mobile_number": "9832011223",
                "registration_code": "WRONG",
                "password": "AdminStrongPassword!2026",
                "confirm_password": "AdminStrongPassword!2026",
                "privacy_acknowledged": True,
            },
        )
        self.assertEqual(resp_bad.status_code, 200)
        self.assertFalse(User.objects.filter(email="ananya.admin@ambitionacademy.test").exists())

        # Valid registration creates AMBITION Admin and sets sender_email
        resp_ok = client.post(
            reverse("accounts:admin_register"),
            {
                "full_name": "Ananya Sen",
                "email": "ananya.admin@ambitionacademy.test",
                "mobile_number": "9832011223",
                "registration_code": "SECRET2026",
                "password": "AdminStrongPassword!2026",
                "confirm_password": "AdminStrongPassword!2026",
                "privacy_acknowledged": True,
            },
        )
        self.assertRedirects(resp_ok, reverse("dashboard:home"))
        admin_user = User.objects.get(email="ananya.admin@ambitionacademy.test")
        inst = Institution.objects.get(admin_user=admin_user)
        self.assertEqual(inst.name, "AMBITION Government Job Academy")
        self.assertEqual(inst.sender_email, "ananya.admin@ambitionacademy.test")

        # Course, Batch, and tomorrow's ClassSession for AMBITION
        cat = Category.objects.first()
        inst_course = Course.objects.create(
            category=cat,
            institution=inst,
            title="AMBITION SSC Target Batch",
            slug="ambition-ssc-target",
            short_summary="SSC Prep",
            description="SSC Prep",
            duration="6 Months",
            is_published=True,
        )
        subj = Subject.objects.create(course=inst_course, name="Reasoning")
        tomorrow = timezone.localdate() + timedelta(days=1)
        batch = Batch.objects.create(
            course=inst_course,
            name="AMB Morning Batch",
            code="AMB-M1",
            timing_label="09:00 AM",
            start_date=timezone.localdate(),
        )
        session = ClassSession.objects.create(
            batch=batch,
            subject=subj,
            topic="Syllogism Practice",
            session_date=tomorrow,
            start_time=time(9, 0),
            end_time=time(10, 30),
            location_or_meeting="Room 2",
        )
        stu_user = User.objects.create_user(email="slg.student@test.com", password="Password123!", full_name="Rohan Pal")
        stu_prof = StudentProfile.objects.create(user=stu_user, full_name="Rohan Pal", mobile="9832099887")
        Enrolment.objects.create(student=stu_prof, course=inst_course, batch=batch, status=Enrolment.Status.ACTIVE)

        mail.outbox.clear()
        send_next_day_reminders(target_date=tomorrow, force=True)

        # Reminder email sent from registered AMBITION admin email
        sent_to_rohan = [m for m in mail.outbox if "slg.student@test.com" in m.to]
        self.assertEqual(len(sent_to_rohan), 1)
        self.assertIn("ananya.admin@ambitionacademy.test", sent_to_rohan[0].from_email)
        self.assertEqual(sent_to_rohan[0].reply_to, ["ananya.admin@ambitionacademy.test"])
        log_entry = NotificationLog.objects.filter(recipient_user=stu_user, class_session=session, channel="email").first()
        self.assertEqual(log_entry.sender_email, "ananya.admin@ambitionacademy.test")

        # Marketing email campaign also uses registered AMBITION admin email
        CommunicationConsent.objects.create(
            user=stu_user,
            contact_name="Rohan Pal",
            email="slg.student@test.com",
            allow_email=True,
            opted_out=False,
        )
        campaign = MarketingCampaign.objects.create(
            name="AMB Mock Test Promo",
            institution=inst,
            campaign_type=MarketingCampaign.CampaignType.UPCOMING_MOCK_TEST,
            audience_segment=MarketingCampaign.AudienceSegment.SELECTED_BATCH,
            target_batch=batch,
            channel=MarketingCampaign.Channel.EMAIL,
            subject="Upcoming Sunday Mock Test",
            message_body="Join our Sunday test!",
            created_by=admin_user,
        )
        mail.outbox.clear()
        execute_campaign(campaign, force_simulation=False)
        self.assertGreaterEqual(len(mail.outbox), 1)
        self.assertIn("ananya.admin@ambitionacademy.test", mail.outbox[0].from_email)
        self.assertEqual(mail.outbox[0].reply_to, ["ananya.admin@ambitionacademy.test"])
