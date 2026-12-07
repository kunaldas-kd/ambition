"""Remove all demo/sample records and switch SiteSetting to clean original production state."""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import ProtectedError

from academics.models import Batch
from accounts.models import User
from assessments.models import MockTest
from core.models import AuditLog, FAQ, SiteSetting, Testimonial
from courses.models import Category, Course
from faculty.models import FacultyProfile
from marketing.models import CommunicationConsent
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice
from notifications.models import DEFAULT_CLASS_REMINDER_BODY, NotificationTemplate, ReminderSetting
from payments.models import PaymentRecord
from results.models import Alumni, PublishedResult
from students.models import Enrolment


class Command(BaseCommand):
    help = "Purge demo/sample data and configure AMBITION as a clean original institute instance."

    def handle(self, *args, **options):
        with transaction.atomic():
            # Remove demo enrolments, batches, courses, materials, notices, tests, results, FAQs
            demo_courses = Course.objects.filter(is_demo=True)
            demo_users = User.objects.filter(email__iendswith="@ambition.demo")

            PaymentRecord.objects.filter(course__in=demo_courses).update(course=None)
            Enrolment.objects.filter(course__in=demo_courses).delete()
            Batch.objects.filter(course__in=demo_courses).delete()
            Batch.objects.filter(code="RRB-MORN-01").delete()

            Material.objects.filter(is_demo=True).delete()
            Notice.objects.filter(is_demo=True).delete()
            CurrentAffairsArticle.objects.filter(is_demo=True).delete()
            MockTest.objects.filter(is_demo=True).delete()
            FAQ.objects.filter(is_demo=True).delete()
            FacultyProfile.objects.filter(is_demo=True).delete()
            PublishedResult.objects.filter(is_demo=True).delete()
            Alumni.objects.filter(is_demo=True).delete()
            Testimonial.objects.filter(is_demo=True).delete()
            for dc in demo_courses:
                try:
                    dc.delete()
                except ProtectedError:
                    dc.is_active = False
                    dc.is_published = False
                    dc.save(update_fields=["is_active", "is_published", "updated_at"])

            # Remove @ambition.demo accounts and their consents
            CommunicationConsent.objects.filter(user__in=demo_users).delete()
            CommunicationConsent.objects.filter(consent_source="demo_seed").delete()
            for du in demo_users:
                try:
                    du.delete()
                except ProtectedError:
                    du.is_active = False
                    du.save(update_fields=["is_active", "updated_at"])

            # Ensure the 8 core government exam categories exist
            category_specs = [
                ("Railway (RRB)", "railway-rrb", "RRB", "NTPC, Group D, ALP, Technician, JE, RPF", "fa-solid fa-train", 1),
                ("SSC", "ssc", "SSC", "CGL, CHSL, MTS, GD, CPO, Selection Post, Stenographer", "fa-solid fa-building-columns", 2),
                ("Banking", "banking", "BANK", "SBI PO / Clerk, IBPS PO / Clerk, IBPS RRB Officer / Office Assistant", "fa-solid fa-landmark", 3),
                ("West Bengal State Recruitment", "wb-state", "WB", "WBPSC, WB Police, Kolkata Police, Clerkship & State Recruitments", "fa-solid fa-shield-halved", 4),
                ("UPSC Foundation", "upsc-foundation", "UPSC", "Civil Services Prelims & Mains Foundation", "fa-solid fa-scale-balanced", 5),
                ("Defence", "defence", "DEF", "NDA, CDS, AFCAT, Agniveer", "fa-solid fa-jet-fighter", 6),
                ("Teaching", "teaching", "TET", "CTET, State TET", "fa-solid fa-chalkboard-user", 7),
                ("Other Central & State Recruitment", "other-exams", "OTHER", "PSU, Court, Post Office & Miscellaneous Govt Exams", "fa-solid fa-file-signature", 8),
            ]
            for name, slug, code, exams, icon, order in category_specs:
                Category.objects.get_or_create(
                    slug=slug,
                    defaults={
                        "name": name,
                        "short_code": code,
                        "exams_covered": exams,
                        "description": f"Structured preparation track covering {exams}.",
                        "icon_class": icon,
                        "display_order": order,
                        "is_active": True,
                    },
                )

            # Ensure default ReminderSetting & NotificationTemplate
            ReminderSetting.get_solo()
            NotificationTemplate.objects.get_or_create(
                code="next_day_class_reminder",
                channel=NotificationTemplate.Channel.EMAIL,
                defaults={
                    "name": "Default Next-Day Class Reminder (Email)",
                    "body_template": DEFAULT_CLASS_REMINDER_BODY,
                    "is_active": True,
                },
            )

            # Clean SiteSetting to original non-demo state
            site = SiteSetting.get_solo()
            site.institute_name = "AMBITION Government Job Academy"
            site.tagline = "Your Dream. Our Guidance."
            site.descriptor = "Government Competitive Exam Preparation"
            site.location_label = "Rajabhatkhawa, Alipurduar, West Bengal, India"
            if "(Demo)" in site.contact_phone:
                site.contact_phone = ""
            if site.contact_email.endswith(".example"):
                site.contact_email = ""
            if site.whatsapp_number == "919000000000":
                site.whatsapp_number = ""
            site.contact_verified = True
            site.show_demo_banner = False
            site.demo_disclaimer = ""
            site.save()

            AuditLog.record(None, "CONVERTED_TO_ORIGINAL", "Removed demo records and switched site to original mode.", "SiteSetting", site.id)

        self.stdout.write(self.style.SUCCESS("Converted AMBITION to original mode (demo data removed)."))
