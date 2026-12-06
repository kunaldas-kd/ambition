"""Idempotent command to seed clearly labelled sample data for AMBITION Government Job Academy."""
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from academics.models import Batch, ClassSession
from accounts.models import User
from admissions.models import Enquiry
from assessments.models import MockTest, Question
from core.models import FAQ, SiteSetting, Testimonial
from courses.models import Category, Course, Subject, SyllabusChapter, SyllabusTopic, SyllabusVersion
from faculty.models import FacultyProfile
from marketing.models import CommunicationConsent, MarketingCampaign
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice
from notifications.models import DEFAULT_CLASS_REMINDER_BODY, NotificationPreference, NotificationTemplate, ReminderSetting
from results.models import PublishedResult
from students.models import Enrolment, StudentProfile


def _minimal_pdf_bytes(title: str, lines: list[str]) -> bytes:
    """Generate a valid minimal single-page PDF document without external PDF libraries."""
    safe_lines = [title] + lines
    text_cmds = ["BT", "/F1 12 Tf", "50 760 Td"]
    for idx, line in enumerate(safe_lines):
        cleaned = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            text_cmds.append(f"({cleaned}) Tj")
        else:
            text_cmds.append(f"0 -18 Td ({cleaned}) Tj")
    text_cmds.append("ET")
    stream_bytes = "\n".join(text_cmds).encode("latin-1", errors="replace")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    header = b"%PDF-1.4\n"
    offsets = []
    body = b""
    cursor = len(header)
    for obj in objs:
        offsets.append(cursor)
        body += obj
        cursor += len(obj)

    xref_pos = len(header) + len(body)
    xref = [f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii")]
    for off in offsets:
        xref.append(f"{off:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return header + body + b"".join(xref) + trailer


class Command(BaseCommand):
    help = "Seed AMBITION exam categories, sample courses, digital syllabi, notices, and optional demo accounts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-demo-users",
            action="store_true",
            help="Create local demo users (Super Admin, Faculty, Content Manager, Marketing Manager, Student) for testing.",
        )

    def handle(self, *args, **options):
        site = SiteSetting.get_solo()
        site.institute_name = "AMBITION Government Job Academy"
        site.tagline = "Your Dream. Our Guidance."
        site.descriptor = "Government Competitive Exam Preparation"
        site.location_label = "Rajabhatkhawa, Alipurduar, West Bengal, India (Demo Location)"
        site.contact_email = "admissions@ambitionacademy.example"
        site.contact_phone = "+91 90000 00000 (Demo)"
        site.whatsapp_number = "919000000000"
        site.contact_verified = False
        site.show_demo_banner = True
        site.save()

        # 1. All 8 documented Exam Categories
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
        categories = {}
        for name, slug, code, exams, icon, order in category_specs:
            cat, _ = Category.objects.update_or_create(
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
            categories[slug] = cat

        # 2. Published Courses (only confirmed/approved courses are marked is_published=True)
        course_specs = [
            (
                "rrb-ntpc-group-d-foundation",
                categories["railway-rrb"],
                "RRB NTPC & Group D Integrated Batch (Sample)",
                "RRB-INT-26",
                "Complete Mathematics, General Intelligence, General Science & Current Affairs for RRB CBT stages.",
                "6 Months",
                Course.LearningMode.HYBRID,
                Decimal("6500.00"),
                True,
            ),
            (
                "ssc-cgl-chsl-combined",
                categories["ssc"],
                "SSC CGL & CHSL Comprehensive Programme (Sample)",
                "SSC-CGL-26",
                "Tier I & Tier II focused coverage across Quantitative Aptitude, English, Reasoning, and GK.",
                "8 Months",
                Course.LearningMode.HYBRID,
                Decimal("8500.00"),
                True,
            ),
            (
                "wb-police-clerkship-target",
                categories["wb-state"],
                "WB Police & WBPSC Clerkship Target Batch (Sample)",
                "WB-TGT-26",
                "Tailored West Bengal recruitment coaching covering Prelims, Mains, and descriptive practice.",
                "5 Months",
                Course.LearningMode.OFFLINE,
                Decimal("5200.00"),
                True,
            ),
            (
                "banking-ibps-sbi-pro",
                categories["banking"],
                "IBPS & SBI PO/Clerk Speed & Accuracy Batch (Sample)",
                "BNK-PRO-26",
                "Data Interpretation, Puzzles, Banking Awareness, and timed sectional mock practice.",
                "6 Months",
                Course.LearningMode.ONLINE,
                Decimal("7000.00"),
                False,
            ),
        ]
        courses = {}
        for slug, cat, title, code, summary, duration, mode, fee, featured in course_specs:
            course, _ = Course.objects.update_or_create(
                slug=slug,
                defaults={
                    "category": cat,
                    "title": title,
                    "code": code,
                    "short_summary": summary,
                    "description": f"{summary} Includes structured digital syllabus, weekly practice sheets, and timed mock evaluations.",
                    "duration": duration,
                    "learning_mode": mode,
                    "fee": fee,
                    "show_fee_publicly": True,
                    "is_active": True,
                    "is_featured": featured,
                    "is_published": True,
                    "is_demo": True,
                },
            )
            courses[slug] = course

        # 3. Digital Course-Wise Syllabus Hierarchy (Course -> Subject -> Chapter -> Topic)
        syllabi_content = {
            "rrb-ntpc-group-d-foundation": [
                ("Quantitative Aptitude", "MATH", [("Number System & Simplification", ["Divisibility & Remainders", "HCF & LCM Applications"]), ("Arithmetic Core", ["Percentage & Ratio", "Time, Speed & Distance"])]),
                ("General Science", "GS", [("Physics & Chemistry Basics", ["Motion, Force & Work", "Acids, Bases & Everyday Chemistry"])]),
            ],
            "ssc-cgl-chsl-combined": [
                ("Quantitative Aptitude", "QUANT", [("Algebra & Geometry", ["Linear & Quadratic Equations", "Triangles & Circles"]), ("Arithmetic", ["Profit, Loss & Discount", "Compound Interest"])]),
                ("English Comprehension", "ENG", [("Grammar & Usage", ["Error Spotting & Active/Passive", "Cloze Test & Reading Comprehension"])]),
            ],
            "wb-police-clerkship-target": [
                ("General Studies & WB GK", "WBGK", [("West Bengal Geography & History", ["Rivers & Districts of West Bengal", "Freedom Movement & Reformers"])]),
                ("Arithmetic & Reasoning", "ARITH", [("Foundation Arithmetic", ["Ratio, Proportion & Averages", "Coding-Decoding & Series"])]),
            ],
            "banking-ibps-sbi-pro": [
                ("Reasoning & Puzzles", "REAS", [("Seating & Floor Puzzles", ["Linear & Circular Arrangements", "Syllogisms & Inequalities"])]),
                ("Data Interpretation", "DI", [("Charts & Caselets", ["Bar, Pie & Tabular DI", "Approximation & Number Series"])]),
            ],
        }
        for slug, subj_list in syllabi_content.items():
            course = courses[slug]
            # Archived v0.9 + Published v1.0
            SyllabusVersion.objects.get_or_create(
                course=course,
                version_label="v0.9",
                defaults={
                    "title": f"{course.title} — Initial Draft Syllabus",
                    "summary": "Earlier archived edition retained for reference.",
                    "status": SyllabusVersion.Status.ARCHIVED,
                },
            )
            sv, _ = SyllabusVersion.objects.update_or_create(
                course=course,
                version_label="v1.0",
                defaults={
                    "title": f"{course.title} — Official Digital Syllabus",
                    "summary": "Latest approved digital syllabus covering all exam-stage modules.",
                    "reference_material": "Standard NCERT Class 6-10 + AMBITION Practice Workbooks",
                    "status": SyllabusVersion.Status.PUBLISHED,
                    "published_at": timezone.now(),
                },
            )
            if not sv.syllabus_pdf:
                pdf_bytes = _minimal_pdf_bytes(
                    f"AMBITION Digital Syllabus - {course.code} ({sv.version_label})",
                    [f"Course: {course.title}", "Status: Published Digital Edition", "Subjects included in portal."],
                )
                sv.syllabus_pdf.save(f"{course.slug}-v1.pdf", ContentFile(pdf_bytes), save=True)

            for s_idx, (s_name, s_code, chap_list) in enumerate(subj_list, start=1):
                subj, _ = Subject.objects.get_or_create(
                    course=course,
                    name=s_name,
                    defaults={"code": s_code, "display_order": s_idx},
                )
                for c_idx, (c_title, topic_titles) in enumerate(chap_list, start=1):
                    chap, _ = SyllabusChapter.objects.get_or_create(
                        syllabus_version=sv,
                        subject=subj,
                        chapter_number=c_idx,
                        defaults={"title": c_title, "description": f"Core chapter covering {c_title}."},
                    )
                    for t_idx, t_title in enumerate(topic_titles, start=1):
                        SyllabusTopic.objects.get_or_create(
                            chapter=chap,
                            title=t_title,
                            defaults={
                                "description": f"Concept clarity and previous-year question drills for {t_title}.",
                                "learning_objectives": f"Solve 90% of exam-level MCQs on {t_title} within target time.",
                                "estimated_hours": Decimal("3.0"),
                                "display_order": t_idx,
                            },
                        )

        # 4. Study Materials (with real sample PDF files)
        rrb_course = courses["rrb-ntpc-group-d-foundation"]
        ssc_course = courses["ssc-cgl-chsl-combined"]
        mat_specs = [
            ("RRB Arithmetic Formula Sheet (Sample PDF)", rrb_course, categories["railway-rrb"], True),
            ("SSC CGL Algebra Practice Workbook (Sample PDF)", ssc_course, categories["ssc"], True),
            ("WB State GK & Constitution Digest (Enrolled Sample)", courses["wb-police-clerkship-target"], categories["wb-state"], False),
        ]
        for title, course, cat, is_pub in mat_specs:
            mat, created = Material.objects.get_or_create(
                title=title,
                defaults={
                    "description": "Sample study resource demonstrating downloadable materials in AMBITION.",
                    "course": course,
                    "category": cat,
                    "file_type": "PDF",
                    "is_public": is_pub,
                    "is_active": True,
                    "is_demo": True,
                },
            )
            if not mat.file:
                pdf_data = _minimal_pdf_bytes(title, [f"Category: {cat.name}", "AMBITION Government Job Academy - Sample Resource"])
                mat.file.save(f"sample-{mat.id}.pdf", ContentFile(pdf_data), save=True)

        # 5. Exam Updates & Current Affairs
        today = timezone.localdate()
        Notice.objects.get_or_create(
            title="RRB NTPC Graduate & Undergraduate Calendar Update (Sample Notice)",
            defaults={
                "exam_name": "RRB NTPC",
                "category": categories["railway-rrb"],
                "description": "Sample exam update entry showing how official recruitment notices with issuing authority and source links appear.",
                "issuing_authority": "Railway Recruitment Board (Official Portal)",
                "official_url": "https://indianrailways.gov.in/",
                "notice_date": today - timedelta(days=3),
                "deadline": today + timedelta(days=25),
                "status": Notice.Status.ACTIVE,
                "is_published": True,
                "is_verified": True,
                "is_demo": True,
            },
        )
        Notice.objects.get_or_create(
            title="SSC Examination Calendar Reference (Sample Notice)",
            defaults={
                "exam_name": "SSC CGL / CHSL",
                "category": categories["ssc"],
                "description": "Verify exact dates and application windows directly on the Staff Selection Commission portal.",
                "issuing_authority": "Staff Selection Commission (SSC)",
                "official_url": "https://ssc.gov.in/",
                "notice_date": today - timedelta(days=5),
                "deadline": today + timedelta(days=18),
                "status": Notice.Status.ACTIVE,
                "is_published": True,
                "is_verified": True,
                "is_demo": True,
            },
        )
        CurrentAffairsArticle.objects.get_or_create(
            slug="sample-national-current-affairs-digest",
            defaults={
                "title": "Weekly Government Exam Current Affairs Digest (Sample)",
                "update_type": CurrentAffairsArticle.UpdateType.DAILY,
                "subject_category": "Polity, Economy & Schemes",
                "summary": "Key policy announcements, constitutional highlights, and economic indicators relevant for competitive exams.",
                "content": "This sample digest demonstrates how AMBITION publishes structured daily and monthly current affairs notes for aspirants.",
                "published_date": today,
                "is_published": True,
                "is_demo": True,
            },
        )

        # 6. FAQs, Sample Verified Faculty, Sample Verified Results & Testimonials (explicitly marked is_demo=True)
        faq_items = [
            ("How do I enquire about batch timings and fees?", "Submit the Admission Enquiry form on the website or use the WhatsApp draft button. Our counselling desk responds during office hours.", "Admissions"),
            ("How does Digital Syllabus Access work?", "Every published course displays its latest approved subject -> chapter -> topic syllabus and downloadable PDF online without requiring paper reprints.", "Syllabus"),
            ("How do Next-Day Class Reminders work?", "Enrolled students with active schedules receive automated reminders the evening before class via In-App, Email, or configured messaging channels.", "Classes & Reminders"),
        ]
        for idx, (q, a, cat_label) in enumerate(faq_items, start=1):
            FAQ.objects.get_or_create(question=q, defaults={"answer": a, "category": cat_label, "display_order": idx, "is_published": True, "is_demo": True})

        FacultyProfile.objects.get_or_create(
            name="Sample Faculty Mentor (Mathematics)",
            defaults={
                "subject": "Quantitative Aptitude & DI",
                "qualification": "M.Sc. Mathematics (Sample Placeholder)",
                "experience_summary": "Sample Profile — Replace with Verified Faculty Details",
                "biography": "Sample faculty placeholder demonstrating verified academic mentor listing.",
                "is_verified": True,
                "is_published": True,
                "is_demo": True,
            },
        )
        PublishedResult.objects.get_or_create(
            student_name="Sample Aspirant A (Demo Record)",
            exam_name="RRB NTPC (Demo)",
            year=2025,
            defaults={
                "rank_or_score": "Stage II Qualified (Sample)",
                "course": rrb_course,
                "is_verified": True,
                "consent_obtained": True,
                "is_published": True,
                "is_demo": True,
            },
        )
        Testimonial.objects.get_or_create(
            student_name="Sample Student Review (Demo)",
            defaults={
                "exam_name": "SSC CHSL (Demo)",
                "quote": "The structured digital syllabus and daily mock drills kept my preparation focused. (Sample placeholder text)",
                "is_verified": True,
                "consent_obtained": True,
                "is_published": True,
                "is_demo": True,
            },
        )

        # 7. Mock Test & Sample Questions
        mock_test, _ = MockTest.objects.get_or_create(
            slug="rrb-ssc-foundation-mock-1",
            defaults={
                "title": "RRB & SSC Combined Practice Mock Test #1 (Sample)",
                "course": rrb_course,
                "category": categories["railway-rrb"],
                "instructions": "5 sample MCQs. +2 marks for correct answer, -0.50 marks for wrong answer. Timer auto-submits on expiry.",
                "duration_minutes": 15,
                "passing_marks": Decimal("4.00"),
                "negative_marking_enabled": True,
                "default_negative_marks": Decimal("0.50"),
                "allow_retake": True,
                "is_published": True,
                "is_public_preview": True,
                "is_demo": True,
            },
        )
        if mock_test.questions.count() == 0:
            sample_qs = [
                ("Quantitative Aptitude", "What is 15% of 240?", "32", "36", "38", "40", "B", "15% of 240 = (15/100) x 240 = 36."),
                ("Quantitative Aptitude", "If a train travels 180 km in 3 hours, what is its average speed?", "50 km/h", "55 km/h", "60 km/h", "65 km/h", "C", "Speed = Distance / Time = 180 / 3 = 60 km/h."),
                ("General Awareness", "Which article of the Indian Constitution deals with the Right to Equality?", "Article 14", "Article 21", "Article 32", "Article 44", "A", "Article 14 guarantees equality before law."),
                ("Reasoning", "Find the next number in the series: 2, 6, 12, 20, 30, ?", "38", "40", "42", "44", "C", "Differences are +4, +6, +8, +10, +12 -> 30 + 12 = 42."),
                ("General Science", "What is the SI unit of electric current?", "Volt", "Watt", "Ampere", "Ohm", "C", "Electric current is measured in Amperes (A)."),
            ]
            for idx, (subj_name, qtxt, a, b, c, d, corr, exp) in enumerate(sample_qs, start=1):
                Question.objects.create(
                    mock_test=mock_test,
                    subject_name=subj_name,
                    question_text=qtxt,
                    option_a=a,
                    option_b=b,
                    option_c=c,
                    option_d=d,
                    correct_option=corr,
                    explanation=exp,
                    marks=Decimal("2.00"),
                    negative_marks=Decimal("0.50"),
                    display_order=idx,
                )
            mock_test.recalculate_total_marks()

        # 8. Reminder Settings & Default Template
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

        # 9. Batch & Tomorrow's ClassSession
        batch, _ = Batch.objects.get_or_create(
            code="RRB-MORN-01",
            defaults={
                "course": rrb_course,
                "name": "RRB Morning Foundation Batch A",
                "timing_label": "Mon-Sat, 08:30 AM - 10:30 AM IST",
                "learning_mode": Course.LearningMode.HYBRID,
                "classroom_or_link": "Hall 1 / Live Hybrid Stream",
                "start_date": today - timedelta(days=10),
                "end_date": today + timedelta(days=170),
                "is_active": True,
            },
        )
        rrb_subj = Subject.objects.filter(course=rrb_course).first()
        if rrb_subj:
            ClassSession.objects.get_or_create(
                batch=batch,
                subject=rrb_subj,
                session_date=today + timedelta(days=1),
                start_time=time(8, 30),
                defaults={
                    "end_time": time(10, 30),
                    "topic": "Percentage & Ratio Problem-Solving Sprint",
                    "mode": Course.LearningMode.HYBRID,
                    "location_or_meeting": "Room 101 / AMBITION Hybrid Portal",
                    "status": ClassSession.Status.SCHEDULED,
                },
            )

        # 10. Optional Demo Users for Local Exploration
        if options.get("with_demo_users"):
            demo_pw = "AmbitionDemo@2026"
            demo_users = [
                ("owner@ambition.demo", "AMBITION Super Admin", User.Role.SUPER_ADMIN, True, True),
                ("admin@ambition.demo", "AMBITION Administrator", User.Role.ADMIN, True, False),
                ("content@ambition.demo", "AMBITION Content Manager", User.Role.CONTENT_MANAGER, False, False),
                ("marketing@ambition.demo", "AMBITION Marketing Manager", User.Role.MARKETING_MANAGER, False, False),
                ("faculty@ambition.demo", "Sample Faculty Mentor", User.Role.FACULTY, False, False),
                ("student@ambition.demo", "Aarav Roy (Demo Student)", User.Role.STUDENT, False, False),
            ]
            created_users = {}
            for email, full_name, role, is_staff, is_super in demo_users:
                u, created = User.objects.get_or_create(
                    email=email,
                    defaults={
                        "full_name": full_name,
                        "role": role,
                        "mobile_number": "9876543210",
                        "is_staff": is_staff,
                        "is_superuser": is_super,
                    },
                )
                if created:
                    u.set_password(demo_pw)
                    u.save()
                created_users[role] = u

            fac_profile = (
                FacultyProfile.objects.filter(name="Sample Faculty Mentor (Mathematics)").first()
                or FacultyProfile.objects.filter(is_demo=True).first()
            )
            if fac_profile and not fac_profile.user:
                fac_profile.user = created_users[User.Role.FACULTY]
                fac_profile.save()
                fac_profile.courses.add(rrb_course)
                batch.faculty.add(fac_profile)

            student_user = created_users[User.Role.STUDENT]
            sp, _ = StudentProfile.objects.get_or_create(
                user=student_user,
                defaults={
                    "full_name": student_user.full_name,
                    "mobile": "9876543210",
                    "course_interest": rrb_course,
                    "privacy_acknowledged_at": timezone.now(),
                },
            )
            NotificationPreference.for_user(student_user)
            Enrolment.objects.get_or_create(
                student=sp,
                course=rrb_course,
                defaults={"batch": batch, "status": Enrolment.Status.ACTIVE},
            )
            CommunicationConsent.objects.get_or_create(
                user=student_user,
                defaults={
                    "contact_name": sp.full_name,
                    "email": student_user.email,
                    "mobile_number": sp.mobile,
                    "allow_email": True,
                    "allow_whatsapp": True,
                    "opted_out": False,
                    "consent_source": "demo_seed",
                },
            )
            mock_test.assigned_batches.add(batch)

        self.stdout.write(self.style.SUCCESS("AMBITION demo data seeded successfully."))
