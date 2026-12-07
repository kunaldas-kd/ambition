"""Tests for digital syllabus, enquiry conversion, batches, timetable, and payments."""
from decimal import Decimal
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from admissions.models import Enquiry
from core.management.commands.seed_demo_data import _minimal_pdf_bytes
from courses.models import Course, SyllabusChapter, SyllabusTopic, SyllabusVersion
from payments.models import PaymentRecord
from students.models import Enrolment, StudentProfile


class SyllabusAndOperationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo_data", "--with-demo-users")

    def setUp(self):
        self.client = Client()
        self.admin = User.objects.get(email="admin@ambition.demo")

    def test_digital_syllabus_hierarchy_and_version_switching(self):
        course = Course.objects.filter(is_published=True).first()
        resp_latest = self.client.get(reverse("courses:detail", args=[course.slug]))
        self.assertEqual(resp_latest.status_code, 200)
        self.assertContains(resp_latest, "v1.0")
        self.assertContains(resp_latest, "Latest Published")

        # Switching to archived version works cleanly
        resp_arch = self.client.get(reverse("courses:detail", args=[course.slug]), {"version": "v0.9"})
        self.assertEqual(resp_arch.status_code, 200)
        self.assertContains(resp_arch, "Archived Version")

        # Syllabus PDF download works
        sv = course.latest_published_syllabus
        resp_pdf = self.client.get(reverse("courses:syllabus_pdf_download", args=[sv.id]))
        self.assertEqual(resp_pdf.status_code, 200)

    def test_enquiry_conversion_to_student_and_payment_receipt_privacy(self):
        course = Course.objects.filter(is_published=True).first()
        enq = Enquiry.objects.create(
            student_name="Subham Bose",
            mobile_number="9831122334",
            email="subham@example.com",
            interested_exam="RRB NTPC",
            preferred_course=course,
            learning_mode="offline",
            consent_given=True,
            consent_at=timezone.now(),
        )
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("dashboard:enquiries"),
            {
                "action": "convert_to_student",
                "enquiry_id": enq.id,
                "convert_course_id": course.id,
            },
        )
        self.assertRedirects(resp, reverse("dashboard:enquiries"))
        enq.refresh_from_db()
        self.assertEqual(enq.status, Enquiry.Status.ADMITTED)
        self.assertIsNotNone(enq.converted_student)
        self.assertTrue(Enrolment.objects.filter(student=enq.converted_student, course=course).exists())

        # Payment receipt created & isolated from other students
        payment = PaymentRecord.objects.create(
            student=enq.converted_student,
            course=course,
            total_fee=Decimal("6500.00"),
            amount_paid=Decimal("3000.00"),
            status=PaymentRecord.Status.PARTIAL,
        )
        self.assertEqual(payment.pending_balance, Decimal("3500.00"))

        other_student = User.objects.get(email="student@ambition.demo")
        self.client.force_login(other_student)
        self.assertEqual(
            self.client.get(reverse("dashboard:payment_receipt", args=[payment.id])).status_code,
            403,
        )
        self.client.force_login(enq.converted_student.user)
        self.assertEqual(
            self.client.get(reverse("dashboard:payment_receipt", args=[payment.id])).status_code,
            200,
        )

    def test_payment_form_validation_and_course_auto_slug_crud(self):
        self.client.force_login(self.admin)
        student = StudentProfile.objects.first()
        course = Course.objects.filter(is_published=True).first()

        # Overpayment rejected by PaymentRecordForm
        resp_bad = self.client.post(
            reverse("dashboard:payments"),
            {
                "student": student.id,
                "course": course.id,
                "total_fee": "5000.00",
                "amount_paid": "6000.00",
                "payment_date": timezone.localdate().isoformat(),
                "payment_method": "cash",
                "status": "paid",
            },
        )
        self.assertEqual(resp_bad.status_code, 200)
        self.assertEqual(PaymentRecord.objects.count(), 0)

        # Valid payment saved & filtered
        resp_ok = self.client.post(
            reverse("dashboard:payments"),
            {
                "student": student.id,
                "course": course.id,
                "total_fee": "5000.00",
                "amount_paid": "2500.00",
                "payment_date": timezone.localdate().isoformat(),
                "payment_method": "upi_offline",
                "payment_reference": "UTR123456",
                "status": "partial",
            },
        )
        self.assertRedirects(resp_ok, reverse("dashboard:payments"))
        self.assertEqual(PaymentRecord.objects.count(), 1)
        resp_filter = self.client.get(reverse("dashboard:payments"), {"q": "UTR123456", "status": "partial"})
        self.assertContains(resp_filter, "2500.00")

        # Course creation without manually entering slug auto-generates slug
        resp_course = self.client.post(
            reverse("dashboard:courses"),
            {
                "category": course.category_id,
                "title": "UPSC Prelims GS Capsule",
                "code": "UPSC-GS",
                "short_summary": "Focused GS revision",
                "description": "Full GS module",
                "duration": "3 Months",
                "learning_mode": "online",
                "is_active": True,
                "is_published": True,
            },
        )
        self.assertRedirects(resp_course, reverse("dashboard:courses"))
        new_course = Course.objects.get(slug="upsc-prelims-gs-capsule")

        # Enrolment rejects batch belonging to a different course; Timetable & Faculty allow session without Subject
        from academics.models import Batch, ClassSession
        other_batch = Batch.objects.filter(is_archived=False).exclude(course=new_course).first()
        if other_batch:
            bad_enr = self.client.post(
                reverse("dashboard:enrolments"),
                {"student": student.id, "course": new_course.id, "batch": other_batch.id, "status": "active"},
            )
            self.assertEqual(bad_enr.status_code, 200)
            self.assertContains(bad_enr, "belongs to")

        new_batch = Batch.objects.create(
            course=new_course,
            name="UPSC Capsule Batch",
            code="UPSC-CAP-1",
            timing_label="Mon-Fri 7AM",
            start_date=timezone.localdate(),
        )
        tt_resp = self.client.post(
            reverse("dashboard:timetable"),
            {
                "batch": new_batch.id,
                "topic": "Prelims Strategy & Orientation",
                "session_date": timezone.localdate().isoformat(),
                "start_time": "07:00",
                "end_time": "08:30",
                "mode": "online",
                "location_or_meeting": "Zoom Link",
                "status": "scheduled",
            },
        )
        self.assertRedirects(tt_resp, reverse("dashboard:timetable"))
        sess = ClassSession.objects.get(batch=new_batch, topic="Prelims Strategy & Orientation")
        self.assertIsNone(sess.subject)
        self.assertEqual(sess.subject_display, new_course.title)
        self.assertContains(self.client.get(reverse("dashboard:timetable")), "Prelims Strategy &amp; Orientation")

        # Faculty batch detail schedules session without manual Subject too
        fac_user = User.objects.get(email="faculty@ambition.demo")
        new_batch.faculty.add(fac_user.faculty_profile)
        self.client.force_login(fac_user)
        fac_post = self.client.post(
            reverse("faculty:batch_detail", args=[new_batch.id]),
            {
                "action": "add_session",
                "subject_id": "",
                "topic": "Current Affairs Drill",
                "session_date": timezone.localdate().isoformat(),
                "start_time": "09:00",
                "end_time": "10:00",
            },
        )
        self.assertRedirects(fac_post, reverse("faculty:batch_detail", args=[new_batch.id]))
        self.assertContains(self.client.get(reverse("faculty:dashboard")), "Current Affairs Drill")

    def test_syllabus_pdf_only_upload_and_student_viewer(self):
        self.client.force_login(self.admin)
        course = Course.objects.filter(is_published=True).first()
        pdf_bytes = _minimal_pdf_bytes(
            "AMBITION Official Syllabus PDF",
            [
                "General Awareness, Quantitative Aptitude, Reasoning & English.",
                "Download and follow the weekly timetable.",
            ],
        )
        uploaded_pdf = SimpleUploadedFile("official-syllabus.pdf", pdf_bytes, content_type="application/pdf")

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp = self.client.post(
                    reverse("dashboard:syllabus"),
                    {
                        "action": "save_version",
                        "course": course.id,
                        "version_label": "v2.0-pdf",
                        "title": "Official Course Syllabus PDF v2.0",
                        "summary": "Official PDF syllabus for students.",
                        "syllabus_pdf": uploaded_pdf,
                        "status": "published",
                    },
                )
                sv = SyllabusVersion.objects.get(course=course, version_label="v2.0-pdf")
                self.assertRedirects(resp, f"/dashboard/syllabus/?course={course.id}&version={sv.id}")

                # Public course detail shows embedded PDF viewer & download only (no hierarchy/visualizer)
                detail_resp = self.client.get(reverse("courses:detail", args=[course.slug]), {"version": "v2.0-pdf"})
                self.assertEqual(detail_resp.status_code, 200)
                view_url = reverse("courses:syllabus_pdf_view", args=[sv.id])
                self.assertContains(detail_resp, view_url)
                self.assertContains(detail_resp, reverse("courses:syllabus_pdf_download", args=[sv.id]))
                self.assertNotContains(detail_resp, "amb-syllabus-viz-data")
                self.assertNotContains(detail_resp, "syllabusTopicsChart")

                # Inline PDF stream returns PDF with SAMEORIGIN framing allowed
                inline_resp = self.client.get(view_url)
                self.assertEqual(inline_resp.status_code, 200)
                self.assertEqual(inline_resp["Content-Type"], "application/pdf")
                self.assertEqual(inline_resp["X-Frame-Options"], "SAMEORIGIN")
                inline_resp.close()

                # Student syllabus portal shows ONLY the PDF viewer & download
                student_user = User.objects.get(email="student@ambition.demo")
                self.client.force_login(student_user)
                stu_resp = self.client.get(reverse("students:syllabus", args=[course.id]), {"version": "v2.0-pdf"})
                self.assertEqual(stu_resp.status_code, 200)
                self.assertContains(stu_resp, view_url)
                self.assertContains(stu_resp, "Official Syllabus PDF")
                self.assertNotContains(stu_resp, "syllabus-progress-chk")

    def test_website_excel_templates_and_bulk_imports(self):
        import io
        import openpyxl
        from faculty.models import FacultyProfile
        from notices.models import Notice
        from results.models import PublishedResult

        self.client.force_login(self.admin)

        # 1. Website provides downloadable .xlsx templates for all supported modules
        for mod in ["students", "courses", "categories", "faculty", "batches", "enrolments", "enquiries", "payments", "results", "notices"]:
            tpl_resp = self.client.get(reverse("dashboard:excel_template", args=[mod]))
            self.assertEqual(tpl_resp.status_code, 200)
            self.assertIn("spreadsheetml.sheet", tpl_resp["Content-Type"])
            wb = openpyxl.load_workbook(io.BytesIO(tpl_resp.content))
            self.assertIn("Import Data", wb.sheetnames)
            self.assertIn("Format Instructions", wb.sheetnames)

        def make_xlsx(headers, rows):
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(headers)
            for r in rows:
                ws.append(r)
            buf = io.BytesIO()
            wb.save(buf)
            buf.seek(0)
            return SimpleUploadedFile("import.xlsx", buf.read(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

        # 2. Import Courses (creates new category + course)
        courses_xlsx = make_xlsx(
            ["category_name", "title", "code", "short_summary", "description", "duration", "learning_mode", "fee", "is_published"],
            [["Defence Exams", "CDS & NDA Foundation Batch", "CDS-NDA-2026", "Officer entry prep.", "Full CDS syllabus coverage.", "8 Months", "hybrid", "9500", "TRUE"]],
        )
        r_courses = self.client.post(reverse("dashboard:excel_import", args=["courses"]), {"excel_file": courses_xlsx})
        self.assertRedirects(r_courses, reverse("dashboard:courses"))
        imported_course = Course.objects.get(code="CDS-NDA-2026")
        self.assertEqual(imported_course.category.name, "Defence Exams")
        self.assertEqual(imported_course.fee, Decimal("9500.00"))

        # 3. Import Students (creates User + StudentProfile + Enrolment)
        students_xlsx = make_xlsx(
            ["full_name", "email", "mobile", "course_code", "education_info", "address"],
            [["Ankita Roy", "ankita.excel@example.com", "9832112233", "CDS-NDA-2026", "B.A. History", "Siliguri, WB"]],
        )
        r_students = self.client.post(reverse("dashboard:excel_import", args=["students"]), {"excel_file": students_xlsx})
        self.assertRedirects(r_students, reverse("dashboard:students"))
        stu = StudentProfile.objects.get(user__email="ankita.excel@example.com")
        self.assertEqual(stu.full_name, "Ankita Roy")
        self.assertTrue(Enrolment.objects.filter(student=stu, course=imported_course, status=Enrolment.Status.ACTIVE).exists())

        # 4. Import Payments, Enquiries, Results, Notices, Faculty
        pay_xlsx = make_xlsx(
            ["student_email_or_mobile", "course_code", "total_fee", "amount_paid", "payment_method", "status"],
            [["ankita.excel@example.com", "CDS-NDA-2026", "9500", "5000", "upi", "partial"]],
        )
        self.client.post(reverse("dashboard:excel_import", args=["payments"]), {"excel_file": pay_xlsx})
        self.assertTrue(PaymentRecord.objects.filter(student=stu, course=imported_course, amount_paid=Decimal("5000.00")).exists())

        enq_xlsx = make_xlsx(
            ["student_name", "mobile_number", "email", "interested_exam", "course_code"],
            [["Suman Paul", "9832445566", "suman.excel@example.com", "NDA", "CDS-NDA-2026"]],
        )
        self.client.post(reverse("dashboard:excel_import", args=["enquiries"]), {"excel_file": enq_xlsx})
        self.assertTrue(Enquiry.objects.filter(student_name="Suman Paul", preferred_course=imported_course).exists())

        fac_xlsx = make_xlsx(
            ["name", "subject", "qualification", "course_codes", "is_verified", "is_published"],
            [["Maj. R. Chatterjee", "General Studies", "M.A.", "CDS-NDA-2026", "TRUE", "TRUE"]],
        )
        self.client.post(reverse("dashboard:excel_import", args=["faculty"]), {"excel_file": fac_xlsx})
        self.assertTrue(FacultyProfile.objects.filter(name="Maj. R. Chatterjee").exists())

        res_xlsx = make_xlsx(
            ["student_name", "exam_name", "rank_or_score", "year", "course_code", "is_verified", "consent_obtained", "is_published"],
            [["Vikram Sen", "CDS I", "AIR 88", "2026", "CDS-NDA-2026", "TRUE", "TRUE", "TRUE"]],
        )
        self.client.post(reverse("dashboard:excel_import", args=["results"]), {"excel_file": res_xlsx})
        self.assertTrue(PublishedResult.objects.filter(student_name="Vikram Sen", is_published=True).exists())

        not_xlsx = make_xlsx(
            ["title", "exam_name", "description", "issuing_authority", "official_url"],
            [["UPSC CDS Notification", "CDS II", "Official UPSC release.", "UPSC", "https://upsc.gov.in/"]],
        )
        self.client.post(reverse("dashboard:excel_import", args=["notices"]), {"excel_file": not_xlsx})
        self.assertTrue(Notice.objects.filter(title="UPSC CDS Notification", is_verified=True).exists())

        # 5. Content Manager cannot import Student operations data (403)
        cm = User.objects.get(email="content@ambition.demo")
        self.client.force_login(cm)
        self.assertEqual(self.client.get(reverse("dashboard:excel_template", args=["students"])).status_code, 403)

    def test_admin_full_edit_capabilities_across_website(self):
        from assessments.models import MockTest, Question
        from core.models import FAQ, SiteSetting, Testimonial
        from courses.models import Subject
        from marketing.models import MarketingCampaign
        from notices.models import CurrentAffairsArticle, Notice
        from notifications.models import NotificationTemplate
        from results.models import PublishedResult

        self.client.force_login(self.admin)
        course = Course.objects.filter(is_published=True).first()

        # 1. Website Hero & About Copy + FAQ + Testimonial edits
        site = SiteSetting.get_solo()
        resp_site = self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_site",
                "institute_name": site.institute_name,
                "tagline": site.tagline,
                "descriptor": site.descriptor,
                "location_label": site.location_label,
                "office_hours": site.office_hours,
                "about_summary": site.about_summary,
                "hero_title": "AMBITION Custom Edited Hero Headline",
                "hero_subtitle": "Custom Edited Subtitle for All Exams",
                "about_mission": "Custom Edited About Mission Copy",
            },
        )
        self.assertRedirects(resp_site, reverse("dashboard:settings"))
        self.assertContains(self.client.get(reverse("core:home")), "AMBITION Custom Edited Hero Headline")
        self.assertContains(self.client.get(reverse("core:about")), "Custom Edited About Mission Copy")

        faq = FAQ.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:settings"), {"edit_faq": faq.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_faq",
                "faq_id": faq.id,
                "question": "Edited FAQ Question?",
                "answer": "Edited FAQ Answer.",
                "category": faq.category,
                "display_order": faq.display_order,
                "is_published": True,
            },
        )
        faq.refresh_from_db()
        self.assertEqual(faq.question, "Edited FAQ Question?")

        testi = Testimonial.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:settings"), {"edit_testimonial": testi.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_testimonial",
                "testimonial_id": testi.id,
                "student_name": "Edited Achiever Name",
                "exam_name": testi.exam_name,
                "quote": testi.quote,
                "is_verified": True,
                "consent_obtained": True,
                "is_published": True,
            },
        )
        testi.refresh_from_db()
        self.assertEqual(testi.student_name, "Edited Achiever Name")

        # 2. Syllabus PDF Version edit
        sv = course.syllabus_versions.first()
        self.client.post(
            reverse("dashboard:syllabus"),
            {
                "action": "save_version",
                "version_id": sv.id,
                "course": course.id,
                "version_label": sv.version_label,
                "title": "Edited Syllabus Version Title",
                "status": sv.status,
            },
        )
        sv.refresh_from_db()
        self.assertEqual(sv.title, "Edited Syllabus Version Title")

        # 3. Student (with Batch), Enrolment, Enquiry edits
        from academics.models import Batch
        student = StudentProfile.objects.first()
        batch = Batch.objects.filter(is_archived=False).first()
        self.assertIsNotNone(batch)
        self.assertEqual(self.client.get(reverse("dashboard:students"), {"edit": student.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:students"),
            {
                "action": "edit_student",
                "student_id": student.id,
                "full_name": "Edited Student Name",
                "email": student.user.email,
                "mobile": student.mobile,
                "course_interest": batch.course_id,
                "batch": batch.id,
                "education_info": "M.Sc. Physics",
                "is_active": True,
            },
        )
        student.refresh_from_db()
        self.assertEqual(student.full_name, "Edited Student Name")
        self.assertTrue(Enrolment.objects.filter(student=student, course=batch.course, batch=batch).exists())

        # Creating student with Batch creates active Enrolment + batch filter works
        self.client.post(
            reverse("dashboard:students"),
            {
                "action": "create_student",
                "full_name": "Batch Direct Student",
                "email": "batch.direct@example.com",
                "mobile": "9832998877",
                "batch": batch.id,
            },
        )
        new_stu = StudentProfile.objects.get(user__email="batch.direct@example.com")
        new_enr = Enrolment.objects.get(student=new_stu, course=batch.course)
        self.assertEqual(new_enr.batch_id, batch.id)
        filter_resp = self.client.get(reverse("dashboard:students"), {"batch": batch.id})
        self.assertContains(filter_resp, "Batch Direct Student")

        # Inline unassign / assign_batch & unassigned filter
        self.client.post(
            reverse("dashboard:students"),
            {"action": "assign_batch", "student_id": new_stu.id, "enrolment_id": new_enr.id, "batch_id": ""},
        )
        new_enr.refresh_from_db()
        self.assertIsNone(new_enr.batch)
        unassigned_resp = self.client.get(reverse("dashboard:students"), {"batch": "unassigned"})
        self.assertContains(unassigned_resp, "Batch Direct Student")
        self.client.post(
            reverse("dashboard:students"),
            {"action": "assign_batch", "student_id": new_stu.id, "enrolment_id": new_enr.id, "batch_id": batch.id},
        )
        new_enr.refresh_from_db()
        self.assertEqual(new_enr.batch_id, batch.id)

        enr = Enrolment.objects.first()
        self.client.post(
            reverse("dashboard:enrolments"),
            {
                "instance_id": enr.id,
                "student": enr.student_id,
                "course": enr.course_id,
                "batch": enr.batch_id or "",
                "status": enr.status,
                "notes": "Edited enrolment note",
            },
        )
        enr.refresh_from_db()
        self.assertEqual(enr.notes, "Edited enrolment note")

        enq = Enquiry.objects.first() or Enquiry.objects.create(
            student_name="Initial Applicant",
            mobile_number="9831000111",
            interested_exam="SSC CGL",
            preferred_course=course,
            learning_mode="offline",
            consent_given=True,
            consent_at=timezone.now(),
        )
        self.assertEqual(self.client.get(reverse("dashboard:enquiries"), {"edit": enq.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:enquiries"),
            {
                "action": "save_enquiry",
                "enquiry_id": enq.id,
                "student_name": "Edited Enquiry Applicant",
                "mobile_number": enq.mobile_number,
                "interested_exam": "WBCS Executive",
                "learning_mode": enq.learning_mode,
                "status": enq.status,
            },
        )
        enq.refresh_from_db()
        self.assertEqual(enq.student_name, "Edited Enquiry Applicant")

        # 4. Notices, Current Affairs, Mock Tests, Questions, Results, Templates, Campaigns edits
        notice = Notice.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:notices"), {"edit_notice": notice.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:notices"),
            {
                "action": "save_notice",
                "notice_id": notice.id,
                "title": "Edited Notice Title",
                "exam_name": notice.exam_name,
                "description": notice.description,
                "issuing_authority": notice.issuing_authority,
                "official_url": notice.official_url or "https://ssc.gov.in/",
                "notice_date": notice.notice_date.isoformat(),
                "status": notice.status,
                "is_published": True,
                "is_verified": bool(notice.official_url),
            },
        )
        notice.refresh_from_db()
        self.assertEqual(notice.title, "Edited Notice Title")

        ca = CurrentAffairsArticle.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:notices"), {"edit_ca": ca.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:notices"),
            {
                "action": "save_ca",
                "ca_id": ca.id,
                "title": "Edited Current Affairs Headline",
                "slug": ca.slug,
                "update_type": ca.update_type,
                "subject_category": ca.subject_category,
                "summary": ca.summary,
                "content": ca.content,
                "published_date": ca.published_date.isoformat(),
                "is_published": True,
            },
        )
        ca.refresh_from_db()
        self.assertEqual(ca.title, "Edited Current Affairs Headline")

        mt = MockTest.objects.first()
        q_obj = mt.questions.first()
        self.assertEqual(self.client.get(reverse("dashboard:tests"), {"edit_test": mt.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:tests"),
            {
                "action": "save_test",
                "test_id": mt.id,
                "title": "Edited Mock Test Title",
                "slug": mt.slug,
                "instructions": mt.instructions,
                "duration_minutes": mt.duration_minutes,
                "passing_marks": mt.passing_marks,
                "default_negative_marks": mt.default_negative_marks,
                "is_published": mt.is_published,
            },
        )
        mt.refresh_from_db()
        self.assertEqual(mt.title, "Edited Mock Test Title")

        self.assertEqual(self.client.get(reverse("dashboard:tests"), {"edit_question": q_obj.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:tests"),
            {
                "action": "save_question",
                "question_id": q_obj.id,
                "test_id": mt.id,
                "subject_name": q_obj.subject_name,
                "difficulty": q_obj.difficulty,
                "question_text": "Edited Question Prompt?",
                "option_a": q_obj.option_a,
                "option_b": q_obj.option_b,
                "option_c": q_obj.option_c,
                "option_d": q_obj.option_d,
                "correct_option": q_obj.correct_option,
                "marks": q_obj.marks,
                "negative_marks": q_obj.negative_marks,
                "display_order": q_obj.display_order,
            },
        )
        q_obj.refresh_from_db()
        self.assertEqual(q_obj.question_text, "Edited Question Prompt?")

        res_obj = PublishedResult.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:results"), {"edit": res_obj.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:results"),
            {
                "instance_id": res_obj.id,
                "student_name": "Edited Topper Name",
                "exam_name": res_obj.exam_name,
                "rank_or_score": res_obj.rank_or_score,
                "year": res_obj.year,
                "is_verified": True,
                "consent_obtained": True,
                "is_published": True,
            },
        )
        res_obj.refresh_from_db()
        self.assertEqual(res_obj.student_name, "Edited Topper Name")

        tpl = NotificationTemplate.objects.first()
        self.assertEqual(self.client.get(reverse("dashboard:reminders"), {"edit_template": tpl.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:reminders"),
            {
                "action": "save_template",
                "template_id": tpl.id,
                "code": tpl.code,
                "name": "Edited Reminder Template",
                "channel": tpl.channel,
                "subject_template": tpl.subject_template,
                "body_template": tpl.body_template,
                "is_active": True,
            },
        )
        tpl.refresh_from_db()
        self.assertEqual(tpl.name, "Edited Reminder Template")

        camp = MarketingCampaign.objects.first() or MarketingCampaign.objects.create(
            name="Initial Promo Campaign",
            campaign_type="new_batch_admission",
            audience_segment="all_opted_in",
            channel="email",
            message_body="New batches opening at AMBITION.",
            created_by=self.admin,
        )
        self.assertEqual(self.client.get(reverse("dashboard:marketing"), {"edit": camp.id}).status_code, 200)
        self.client.post(
            reverse("dashboard:marketing"),
            {
                "action": "save_campaign",
                "campaign_id": camp.id,
                "name": "Edited Campaign Name",
                "campaign_type": camp.campaign_type,
                "audience_segment": camp.audience_segment,
                "channel": camp.channel,
                "message_body": camp.message_body,
            },
        )
        camp.refresh_from_db()
        self.assertEqual(camp.name, "Edited Campaign Name")

    def test_monthly_billing_window_arrears_and_one_year_advance(self):
        from datetime import date
        from payments.models import MonthlyFeeSchedule
        from payments.services import compute_month_billing_window

        # 1. Collection window: Jan fee -> Jan 25 to Feb 7; Dec fee -> Dec 25 to next Jan 7
        jan_open, jan_due = compute_month_billing_window(2026, 1)
        self.assertEqual(jan_open, date(2026, 1, 25))
        self.assertEqual(jan_due, date(2026, 2, 7))
        dec_open, dec_due = compute_month_billing_window(2026, 12)
        self.assertEqual(dec_open, date(2026, 12, 25))
        self.assertEqual(dec_due, date(2027, 1, 7))

        self.client.force_login(self.admin)
        student = User.objects.get(email="student@ambition.demo").student_profile
        course = Course.objects.filter(is_published=True).first()

        # 2. Generate 4 missed months (Jan-Apr 2026), verify window & overdue state, then settle together
        for m in (1, 2, 3, 4):
            self.client.post(
                reverse("dashboard:payments"),
                {
                    "action": "generate_dues",
                    "course": course.id,
                    "student": student.id,
                    "billing_month": m,
                    "billing_year": 2026,
                    "monthly_fee": "800.00",
                    "window_start_day": 25,
                    "next_month_due_day": 7,
                },
            )
        jan_sched = MonthlyFeeSchedule.objects.get(student=student, course=course, billing_year=2026, billing_month=1)
        self.assertTrue(jan_sched.is_window_open_as_of(date(2026, 1, 26)))
        self.assertTrue(jan_sched.is_window_open_as_of(date(2026, 2, 5)))
        self.assertTrue(jan_sched.is_overdue_as_of(date(2026, 2, 10)))

        # Settle all 4 missed months together in one combined payment
        settle_resp = self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "settle_dues",
                "student_id": student.id,
                "course_id": course.id,
                "payment_method": "upi_offline",
            },
        )
        self.assertRedirects(settle_resp, reverse("dashboard:payments"))
        arrears_pr = PaymentRecord.objects.get(student=student, course=course, payment_plan=PaymentRecord.PaymentPlan.ARREARS_SETTLEMENT)
        self.assertEqual(arrears_pr.total_fee, Decimal("3200.00"))
        self.assertEqual(arrears_pr.amount_paid, Decimal("3200.00"))
        self.assertEqual(arrears_pr.months_covered, 4)
        self.assertEqual(
            MonthlyFeeSchedule.objects.filter(student=student, course=course, status=MonthlyFeeSchedule.Status.PAID, payment_record=arrears_pr).count(),
            4,
        )

        # 3. Collect 1 full year (12 months) upfront advance (May 2026 - Apr 2027)
        adv_resp = self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "record_monthly",
                "student": student.id,
                "course": course.id,
                "start_month": 5,
                "start_year": 2026,
                "months_count": 12,
                "monthly_fee": "800.00",
                "payment_date": "2026-05-02",
                "payment_method": "cash",
                "window_start_day": 25,
                "next_month_due_day": 7,
            },
        )
        self.assertRedirects(adv_resp, reverse("dashboard:payments"))
        adv_pr = PaymentRecord.objects.get(student=student, course=course, payment_plan=PaymentRecord.PaymentPlan.ANNUAL_ADVANCE)
        self.assertEqual(adv_pr.total_fee, Decimal("9600.00"))
        self.assertEqual(adv_pr.months_covered, 12)
        self.assertEqual(adv_pr.monthly_entries.filter(status=MonthlyFeeSchedule.Status.PAID).count(), 12)

        # Receipt & Student Portal payments view show coverage & zero overdue arrears
        rcpt = self.client.get(reverse("dashboard:payment_receipt", args=[adv_pr.id]))
        self.assertEqual(rcpt.status_code, 200)
        self.assertContains(rcpt, adv_pr.coverage_label)

        self.client.force_login(student.user)
        stu_pay = self.client.get(reverse("students:payments"))
        self.assertEqual(stu_pay.status_code, 200)
        self.assertContains(stu_pay, adv_pr.coverage_label)
        self.assertContains(stu_pay, "Jan 2026")

    def test_one_time_admission_fee_collected_on_student_add_convert_and_excel(self):
        import io
        import openpyxl

        self.client.force_login(self.admin)
        course = Course.objects.filter(is_published=True).first()

        # 1. Add student directly without selecting a course yet -> Admission Fee recorded immediately
        add_resp = self.client.post(
            reverse("dashboard:students"),
            {
                "action": "create_student",
                "full_name": "Riya Sen",
                "email": "riya.sen@example.com",
                "mobile": "9832098765",
                "admission_fee": "1500.00",
                "admission_fee_method": "upi_offline",
                "admission_fee_reference": "ADM-UPI-001",
            },
        )
        self.assertRedirects(add_resp, reverse("dashboard:students"))
        riya = StudentProfile.objects.get(user__email="riya.sen@example.com")
        adm_pr = PaymentRecord.objects.get(student=riya, payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE)
        self.assertIsNone(adm_pr.course)
        self.assertEqual(adm_pr.amount_paid, Decimal("1500.00"))
        self.assertEqual(adm_pr.total_fee, Decimal("1500.00"))
        self.assertEqual(adm_pr.status, PaymentRecord.Status.PAID)

        rcpt = self.client.get(reverse("dashboard:payment_receipt", args=[adm_pr.id]))
        self.assertEqual(rcpt.status_code, 200)
        self.assertContains(rcpt, "Institute Admission")
        self.assertContains(rcpt, "One-Time Admission Fee")

        self.client.force_login(riya.user)
        stu_pay = self.client.get(reverse("students:payments"))
        self.assertEqual(stu_pay.status_code, 200)
        self.assertContains(stu_pay, "Institute Admission")
        self.assertContains(stu_pay, "One-Time Admission Fee")

        # 2. Convert Enquiry to Student with Admission Fee
        self.client.force_login(self.admin)
        enq = Enquiry.objects.create(
            student_name="Anirban Das",
            mobile_number="9832012345",
            email="anirban.das@example.com",
            interested_exam="WBCS",
            preferred_course=course,
            learning_mode="offline",
            consent_given=True,
            consent_at=timezone.now(),
        )
        conv_resp = self.client.post(
            reverse("dashboard:enquiries"),
            {
                "action": "convert_to_student",
                "enquiry_id": enq.id,
                "admission_fee": "1200.00",
            },
        )
        self.assertRedirects(conv_resp, reverse("dashboard:enquiries"))
        anirban = StudentProfile.objects.get(user__email="anirban.das@example.com")
        conv_pr = PaymentRecord.objects.get(student=anirban, payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE)
        self.assertEqual(conv_pr.course, course)
        self.assertEqual(conv_pr.amount_paid, Decimal("1200.00"))

        # 3. Bulk Excel import with admission_fee records once & stays idempotent on re-import
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Import Data"
        ws.append(["full_name", "email", "mobile", "password", "course_code", "batch_code", "admission_fee", "education_info", "address", "is_active"])
        ws.append(["Tania Roy", "tania.roy@example.com", "9832077889", "", course.code, "", "1800", "B.A.", "Alipurduar", "TRUE"])
        buf = io.BytesIO()
        wb.save(buf)

        buf.seek(0)
        imp_resp = self.client.post(
            reverse("dashboard:excel_import", args=["students"]),
            {"excel_file": SimpleUploadedFile("students.xlsx", buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertRedirects(imp_resp, reverse("dashboard:students"))
        tania = StudentProfile.objects.get(user__email="tania.roy@example.com")
        tania_adm = PaymentRecord.objects.filter(student=tania, payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE)
        self.assertEqual(tania_adm.count(), 1)
        self.assertEqual(tania_adm.first().amount_paid, Decimal("1800.00"))

        # Re-importing the same Excel row does not duplicate the one-time Admission Fee
        buf.seek(0)
        self.client.post(
            reverse("dashboard:excel_import", args=["students"]),
            {"excel_file": SimpleUploadedFile("students.xlsx", buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(
            PaymentRecord.objects.filter(student=tania, payment_plan=PaymentRecord.PaymentPlan.ADMISSION_FEE).count(),
            1,
        )

    def test_online_and_offline_desk_payment_methods_gpay_phonepe_cash(self):
        self.client.force_login(self.admin)
        course = Course.objects.filter(is_published=True).first()

        # 1. Online (Google Pay at Desk) during Student Add
        self.client.post(
            reverse("dashboard:students"),
            {
                "action": "create_student",
                "full_name": "Souvik Paul",
                "email": "souvik.paul@example.com",
                "mobile": "9832066554",
                "course_interest": course.id,
                "admission_fee": "1500.00",
                "admission_fee_method": PaymentRecord.Method.GOOGLE_PAY,
                "admission_fee_reference": "GPAY-TXN-8811",
            },
        )
        souvik = StudentProfile.objects.get(user__email="souvik.paul@example.com")
        gpay_pr = PaymentRecord.objects.get(student=souvik, payment_method=PaymentRecord.Method.GOOGLE_PAY)
        self.assertTrue(gpay_pr.is_online_method)
        self.assertEqual(gpay_pr.collection_mode, "Online (Desk)")

        # 2. Online (PhonePe at Desk) during Enquiry Conversion
        enq = Enquiry.objects.create(
            student_name="Mousumi Dey",
            mobile_number="9832055443",
            email="mousumi.dey@example.com",
            interested_exam="SSC CHSL",
            preferred_course=course,
            learning_mode="offline",
            consent_given=True,
            consent_at=timezone.now(),
        )
        self.client.post(
            reverse("dashboard:enquiries"),
            {
                "action": "convert_to_student",
                "enquiry_id": enq.id,
                "admission_fee": "1200.00",
                "admission_fee_method": PaymentRecord.Method.PHONEPE,
                "admission_fee_reference": "PHONEPE-REF-4422",
            },
        )
        mousumi = StudentProfile.objects.get(user__email="mousumi.dey@example.com")
        phonepe_pr = PaymentRecord.objects.get(student=mousumi, payment_method=PaymentRecord.Method.PHONEPE)
        self.assertTrue(phonepe_pr.is_online_method)
        self.assertEqual(phonepe_pr.collection_mode, "Online (Desk)")

        # 3. Offline (Cash at Desk) for Monthly Fee Collection
        self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "record_monthly",
                "student": souvik.id,
                "course": course.id,
                "start_month": 6,
                "start_year": 2026,
                "months_count": 1,
                "monthly_fee": "900.00",
                "payment_date": "2026-06-28",
                "payment_method": PaymentRecord.Method.CASH,
                "window_start_day": 25,
                "next_month_due_day": 7,
            },
        )
        cash_pr = PaymentRecord.objects.get(student=souvik, payment_method=PaymentRecord.Method.CASH)
        self.assertFalse(cash_pr.is_online_method)
        self.assertEqual(cash_pr.collection_mode, "Offline")

        # 4. Payments dashboard shows Online & Offline options without gateway placeholder, and mode filter works
        pay_page = self.client.get(reverse("dashboard:payments"))
        self.assertEqual(pay_page.status_code, 200)
        self.assertNotContains(pay_page, "Online Gateway (Not Configured)")
        self.assertContains(pay_page, "Google Pay")
        self.assertContains(pay_page, "PhonePe")
        self.assertContains(pay_page, "Cash")

        online_filtered = self.client.get(reverse("dashboard:payments"), {"mode": "online"})
        self.assertContains(online_filtered, gpay_pr.receipt_number)
        self.assertContains(online_filtered, phonepe_pr.receipt_number)
        self.assertNotContains(online_filtered, cash_pr.receipt_number)

        offline_filtered = self.client.get(reverse("dashboard:payments"), {"mode": "offline"})
        self.assertContains(offline_filtered, cash_pr.receipt_number)
        self.assertNotContains(offline_filtered, gpay_pr.receipt_number)

        # 5. Receipt & Student portal show Mode & Method cleanly
        rcpt = self.client.get(reverse("dashboard:payment_receipt", args=[gpay_pr.id]))
        self.assertEqual(rcpt.status_code, 200)
        self.assertContains(rcpt, "Online (Desk)")
        self.assertContains(rcpt, "Google Pay")

        self.client.force_login(souvik.user)
        stu_pay = self.client.get(reverse("students:payments"))
        self.assertEqual(stu_pay.status_code, 200)
        self.assertContains(stu_pay, "Google Pay")
        self.assertContains(stu_pay, "Offline")

    def test_institute_fee_settings_prefill_and_unified_payment_form(self):
        from core.models import SiteSetting

        self.client.force_login(self.admin)

        # 1. Admin configures default Admission Fee & Monthly Fee via Settings
        resp_settings = self.client.post(
            reverse("dashboard:settings"),
            {
                "action": "save_fees",
                "default_admission_fee": "2000.00",
                "default_monthly_fee": "750.00",
            },
        )
        self.assertRedirects(resp_settings, reverse("dashboard:settings"))
        site = SiteSetting.get_solo()
        self.assertEqual(site.default_admission_fee, Decimal("2000.00"))
        self.assertEqual(site.default_monthly_fee, Decimal("750.00"))

        # Setup page section="fees" also updates defaults
        resp_setup = self.client.post(
            reverse("dashboard:setup"),
            {
                "section": "fees",
                "default_admission_fee": "1800.00",
                "default_monthly_fee": "850.00",
            },
        )
        self.assertRedirects(resp_setup, reverse("dashboard:setup"))
        site.refresh_from_db()
        self.assertEqual(site.default_admission_fee, Decimal("1800.00"))
        self.assertEqual(site.default_monthly_fee, Decimal("850.00"))

        # 2. Student Add & Enquiry Convert pages pre-fill configured Admission Fee
        course = Course.objects.filter(is_published=True).first()
        Enquiry.objects.create(
            student_name="Pritam Kar",
            mobile_number="9832044112",
            email="pritam.kar@example.com",
            interested_exam="SSC CGL",
            preferred_course=course,
            learning_mode="offline",
            consent_given=True,
            consent_at=timezone.now(),
        )
        stu_page = self.client.get(reverse("dashboard:students"))
        self.assertContains(stu_page, "1800.00")
        enq_page = self.client.get(reverse("dashboard:enquiries"))
        self.assertContains(enq_page, "1800.00")

        # 3. Payments page contains ONE unified control form & pre-fills configured Monthly Fee
        pay_page = self.client.get(reverse("dashboard:payments"))
        self.assertEqual(pay_page.status_code, 200)
        self.assertContains(pay_page, 'id="unifiedPaymentForm"')
        self.assertContains(pay_page, 'id="payableSummaryBox"')
        self.assertContains(pay_page, 'id="id_calculated_total"')
        self.assertContains(pay_page, "Total Payable Amount")
        self.assertContains(pay_page, "Unified Payment Control Form")
        self.assertContains(pay_page, "850.00")
        self.assertContains(pay_page, "1800.00")
        # Legacy separate payment forms are removed
        self.assertNotContains(pay_page, "Record Custom / General Fee Payment")
        self.assertNotContains(pay_page, "Collect Monthly / Arrears / Advance Fee")

        # 4. Submitting record_monthly without monthly_fee uses configured default (850.00)
        student = User.objects.get(email="student@ambition.demo").student_profile
        course = Course.objects.filter(is_published=True).first()
        r_mon = self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "record_monthly",
                "student": student.id,
                "course": course.id,
                "start_month": 8,
                "start_year": 2026,
                "months_count": 2,
                "payment_date": "2026-08-26",
                "payment_method": PaymentRecord.Method.GOOGLE_PAY,
                "payment_reference": "GPAY-DEF-850",
                "window_start_day": 25,
                "next_month_due_day": 7,
            },
        )
        self.assertRedirects(r_mon, reverse("dashboard:payments"))
        pr = PaymentRecord.objects.get(student=student, payment_reference="GPAY-DEF-850")
        self.assertEqual(pr.monthly_fee, Decimal("850.00"))
        self.assertEqual(pr.total_fee, Decimal("1700.00"))
        self.assertEqual(pr.amount_paid, Decimal("1700.00"))

        # 5. Settling dues using unified form's student/course field names works too
        self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "generate_dues",
                "course": course.id,
                "student": student.id,
                "billing_month": 10,
                "billing_year": 2026,
                "window_start_day": 25,
                "next_month_due_day": 7,
            },
        )
        r_settle = self.client.post(
            reverse("dashboard:payments"),
            {
                "action": "settle_dues",
                "student": student.id,
                "course": course.id,
                "payment_method": PaymentRecord.Method.CASH,
            },
        )
        self.assertRedirects(r_settle, reverse("dashboard:payments"))
        settle_pr = PaymentRecord.objects.get(student=student, payment_plan=PaymentRecord.PaymentPlan.ARREARS_SETTLEMENT)
        self.assertEqual(settle_pr.amount_paid, Decimal("850.00"))

    def test_attendance_system_admin_faculty_and_student_isolation(self):
        from academics.models import Batch, StudentAttendance

        batch = Batch.objects.first()
        student = User.objects.get(email="student@ambition.demo").student_profile
        faculty_user = User.objects.get(email="faculty@ambition.demo")
        faculty_profile = faculty_user.faculty_profile
        batch.faculty.add(faculty_profile)
        Enrolment.objects.get_or_create(student=student, course=batch.course, defaults={"batch": batch, "status": Enrolment.Status.ACTIVE})
        enr = Enrolment.objects.get(student=student, course=batch.course)
        enr.batch = batch
        enr.save()

        # 1. Admin views checkbox attendance register & marks Absent (unchecked) via checkbox mode
        self.client.force_login(self.admin)
        admin_get = self.client.get(reverse("dashboard:attendance"), {"batch": batch.id})
        self.assertContains(admin_get, f'name="present_{student.id}"')
        att_date = "2026-12-05"
        r_admin = self.client.post(
            reverse("dashboard:attendance"),
            {
                "batch_id": batch.id,
                "attendance_date": att_date,
                "attendance_mode": "checkbox",
                f"remarks_{student.id}": "Sick leave informed",
            },
        )
        self.assertRedirects(r_admin, f"{reverse('dashboard:attendance')}?batch={batch.id}&date={att_date}")
        att_rec = StudentAttendance.objects.get(batch=batch, student=student, attendance_date=att_date)
        self.assertEqual(att_rec.status, StudentAttendance.Status.ABSENT)

        # 2. Assigned Faculty updates attendance as Present (checked) via checkbox mode on /faculty/batches/<id>/
        self.client.force_login(faculty_user)
        fac_get = self.client.get(reverse("faculty:batch_detail", args=[batch.id]))
        self.assertContains(fac_get, f'name="present_{student.id}"')
        r_fac = self.client.post(
            reverse("faculty:batch_detail", args=[batch.id]),
            {
                "action": "mark_attendance",
                "attendance_date": "2026-12-06",
                "attendance_mode": "checkbox",
                f"present_{student.id}": "1",
                f"remarks_{student.id}": "Attended morning lecture",
            },
        )
        self.assertRedirects(r_fac, f"{reverse('faculty:batch_detail', args=[batch.id])}?date=2026-12-06")
        self.assertEqual(
            StudentAttendance.objects.get(batch=batch, student=student, attendance_date="2026-12-06").status,
            StudentAttendance.Status.PRESENT,
        )

        # 3. Student views own attendance summary (1 Present, 1 Absent => 50.0%) & cannot open Admin attendance
        self.client.force_login(student.user)
        stu_att = self.client.get(reverse("students:attendance"))
        self.assertEqual(stu_att.status_code, 200)
        self.assertContains(stu_att, "50.0%")
        self.assertContains(stu_att, "Attended morning lecture")
        self.assertEqual(self.client.get(reverse("dashboard:attendance")).status_code, 403)





