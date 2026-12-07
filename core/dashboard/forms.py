"""ModelForms for the custom AMBITION Admin Dashboard."""
from django import forms
from django.utils import timezone

from academics.models import Batch, ClassSession
from accounts.models import User
from admissions.models import Enquiry
from assessments.models import MockTest, Question
from core.models import FAQ, SiteSetting, Testimonial
from core.validators import normalize_indian_mobile
from courses.models import Category, Course, Subject, SyllabusChapter, SyllabusTopic, SyllabusVersion
from faculty.models import FacultyProfile
from marketing.models import MarketingCampaign
from materials.models import Material
from notices.models import CurrentAffairsArticle, Notice
from notifications.models import NotificationTemplate, ReminderSetting
from payments.models import PaymentRecord
from payments.services import get_enabled_payment_methods
from results.models import Alumni, PublishedResult
from students.models import Enrolment, StudentProfile


def _style_form(form: forms.BaseForm):
    for name, field in form.fields.items():
        widget = field.widget
        if isinstance(widget, (forms.CheckboxInput,)):
            widget.attrs.setdefault("class", "form-check-input")
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form(self)


class CategoryForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    class Meta:
        model = Category
        fields = ["name", "slug", "short_code", "exams_covered", "description", "icon_class", "display_order", "is_active"]
        widgets = {"exams_covered": forms.Textarea(attrs={"rows": 2}), "description": forms.Textarea(attrs={"rows": 2})}


class CourseForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    class Meta:
        model = Course
        fields = [
            "category", "title", "slug", "code", "short_summary", "description",
            "duration", "learning_mode", "fee", "show_fee_publicly", "image",
            "is_active", "is_featured", "is_published",
        ]
        widgets = {"short_summary": forms.Textarea(attrs={"rows": 2}), "description": forms.Textarea(attrs={"rows": 4})}

    def clean_fee(self):
        fee = self.cleaned_data.get("fee")
        if fee is not None and fee < 0:
            raise forms.ValidationError("Course fee cannot be negative.")
        return fee


class SubjectForm(StyledModelForm):
    class Meta:
        model = Subject
        fields = ["course", "name", "code", "description", "display_order"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class SyllabusVersionForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["syllabus_pdf"].required = not bool(self.instance and self.instance.pk and self.instance.syllabus_pdf)
        self.fields["syllabus_pdf"].help_text = "Upload official Syllabus PDF file (max 10 MB). Students view this PDF only."

    class Meta:
        model = SyllabusVersion
        fields = ["course", "version_label", "title", "summary", "syllabus_pdf", "status"]
        widgets = {"summary": forms.Textarea(attrs={"rows": 2})}


class SyllabusChapterForm(StyledModelForm):
    class Meta:
        model = SyllabusChapter
        fields = ["syllabus_version", "subject", "chapter_number", "title", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class SyllabusTopicForm(StyledModelForm):
    class Meta:
        model = SyllabusTopic
        fields = ["chapter", "title", "description", "learning_objectives", "reference_material", "estimated_hours", "display_order"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 2}),
            "learning_objectives": forms.Textarea(attrs={"rows": 2}),
            "reference_material": forms.Textarea(attrs={"rows": 2}),
        }


class BatchForm(StyledModelForm):
    class Meta:
        model = Batch
        fields = [
            "course", "name", "code", "faculty", "timing_label",
            "learning_mode", "classroom_or_link", "start_date", "end_date",
            "is_active", "is_archived",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "End date cannot be earlier than start date.")
        return cleaned


class ClassSessionForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].required = False
        self.fields["subject"].empty_label = "General / Course Session (Optional)"

    class Meta:
        model = ClassSession
        fields = [
            "batch", "subject", "faculty", "topic", "session_date",
            "start_time", "end_time", "mode", "location_or_meeting", "notes", "status",
        ]
        widgets = {
            "session_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        batch = cleaned.get("batch")
        subject = cleaned.get("subject")
        if start and end and end <= start:
            self.add_error("end_time", "End time must be after start time.")
        if batch and subject and subject.course_id != batch.course_id:
            self.add_error("subject", f"Subject '{subject.name}' belongs to '{subject.course.title}', not '{batch.course.title}'.")
        return cleaned


def _clean_student_course_and_batch(form: forms.Form, cleaned: dict) -> dict:
    """Ensure selected batch belongs to selected course, or auto-fill course from batch."""
    course = cleaned.get("course_interest")
    batch = cleaned.get("batch")
    if batch and course and batch.course_id != course.id:
        form.add_error("batch", f"Selected batch belongs to '{batch.course.title}', not '{course.title}'.")
    elif batch and not course:
        cleaned["course_interest"] = batch.course
    return cleaned


class AdminStudentCreateForm(forms.Form):
    full_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"class": "form-control"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": "form-control"}))
    mobile = forms.CharField(max_length=15, widget=forms.TextInput(attrs={"class": "form-control"}))
    password = forms.CharField(
        required=False,
        help_text="Leave blank to auto-generate a random password (can be reset anytime via Edit Student).",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    course_interest = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_active=True),
        required=False,
        label="Course",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    batch = forms.ModelChoiceField(
        queryset=Batch.objects.filter(is_archived=False).select_related("course"),
        required=False,
        label="Assigned Batch",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    education_info = forms.CharField(max_length=255, required=False, widget=forms.TextInput(attrs={"class": "form-control"}))
    admission_fee = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="One-Time Admission Fee (INR)",
        help_text="Collected once at the time of adding the student (optional if zero/waived).",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "placeholder": "e.g., 1500"}),
    )
    admission_fee_method = forms.ChoiceField(
        choices=PaymentRecord.Method.choices,
        required=False,
        initial=PaymentRecord.Method.CASH,
        label="Admission Fee Payment Method (Online / Offline)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    admission_fee_reference = forms.CharField(
        required=False,
        max_length=120,
        label="Admission Fee Reference (Optional)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Google Pay / PhonePe / UPI Ref (optional)"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        enabled = get_enabled_payment_methods()
        if enabled:
            self.fields["admission_fee_method"].choices = enabled

    def clean_mobile(self):
        return normalize_indian_mobile(self.cleaned_data["mobile"])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def clean(self):
        return _clean_student_course_and_batch(self, super().clean())


class AdminStudentEditForm(forms.Form):
    full_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"class": "form-control"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": "form-control"}))
    mobile = forms.CharField(max_length=15, widget=forms.TextInput(attrs={"class": "form-control"}))
    course_interest = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_active=True),
        required=False,
        label="Course",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    batch = forms.ModelChoiceField(
        queryset=Batch.objects.filter(is_archived=False).select_related("course"),
        required=False,
        label="Assigned Batch",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    education_info = forms.CharField(max_length=255, required=False, widget=forms.TextInput(attrs={"class": "form-control"}))
    admission_fee = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="One-Time Admission Fee (INR)",
        help_text="Collected once at the time of adding the student (optional if zero/waived).",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "placeholder": "e.g., 1500"}),
    )
    admission_fee_method = forms.ChoiceField(
        choices=PaymentRecord.Method.choices,
        required=False,
        initial=PaymentRecord.Method.CASH,
        label="Admission Fee Payment Method (Online / Offline)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    admission_fee_reference = forms.CharField(
        required=False,
        max_length=120,
        label="Admission Fee Reference (Optional)",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Google Pay / PhonePe / UPI Ref (optional)"}),
    )
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))
    is_active = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))
    new_password = forms.CharField(
        required=False,
        help_text="Optional: enter a new password only if resetting the student's login password.",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, student_instance: StudentProfile | None = None, **kwargs):
        self.student_instance = student_instance
        super().__init__(*args, **kwargs)
        enabled = get_enabled_payment_methods()
        if enabled:
            self.fields["admission_fee_method"].choices = enabled

    def clean_mobile(self):
        return normalize_indian_mobile(self.cleaned_data["mobile"])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.student_instance:
            qs = qs.exclude(pk=self.student_instance.user_id)
        if qs.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def clean(self):
        return _clean_student_course_and_batch(self, super().clean())


class AdminEnquiryEditForm(StyledModelForm):
    class Meta:
        model = Enquiry
        fields = [
            "student_name", "mobile_number", "email", "interested_exam",
            "preferred_course", "learning_mode", "message", "status",
            "assigned_to", "internal_notes",
        ]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 2}),
            "internal_notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.filter(
            role__in=[User.Role.SUPER_ADMIN, User.Role.ADMIN]
        )

    def clean_mobile_number(self):
        return normalize_indian_mobile(self.cleaned_data["mobile_number"])


class EnrolmentForm(StyledModelForm):
    class Meta:
        model = Enrolment
        fields = ["student", "course", "batch", "status", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def clean(self):
        cleaned = super().clean()
        course = cleaned.get("course")
        batch = cleaned.get("batch")
        if course and batch and batch.course_id != course.id:
            self.add_error("batch", f"Batch '{batch.name}' belongs to '{batch.course.title}', not '{course.title}'.")
        return cleaned


class FacultyForm(StyledModelForm):
    account_email = forms.EmailField(
        required=True,
        label="Faculty Email ID *",
        help_text="Required: Faculty uses this Email ID to log in via Admin & Faculty Login.",
        widget=forms.EmailInput(attrs={"placeholder": "faculty@yourinstitute.com"}),
    )
    account_password = forms.CharField(
        required=False,
        min_length=6,
        label="Faculty Login Password *",
        help_text="Required when adding a new Faculty account (min 6 characters). Leave blank when editing to keep existing password.",
        widget=forms.PasswordInput(attrs={"placeholder": "Minimum 6 characters"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        has_user = bool(self.instance and self.instance.pk and self.instance.user_id)
        self.fields["account_password"].required = not has_user
        if has_user:
            self.fields["account_email"].initial = self.instance.user.email
            self.fields["account_password"].label = "Reset Login Password (Optional)"

    def clean(self):
        cleaned = super().clean()
        email = (cleaned.get("account_email") or "").strip().lower()
        pw = cleaned.get("account_password") or ""
        has_user = bool(self.instance and self.instance.pk and self.instance.user_id)
        if not email:
            self.add_error("account_email", "Faculty Email ID is required for login.")
        if not has_user and not pw:
            self.add_error("account_password", "Faculty Login Password is required when creating a faculty account.")
        return cleaned

    class Meta:
        model = FacultyProfile
        fields = [
            "name", "account_email", "account_password",
            "subject", "qualification", "experience_summary",
            "biography", "photo", "courses", "is_verified", "is_published",
        ]
        widgets = {"biography": forms.Textarea(attrs={"rows": 3})}


class MaterialForm(StyledModelForm):
    class Meta:
        model = Material
        fields = ["title", "description", "course", "subject", "category", "file", "file_type", "is_public", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def clean(self):
        cleaned = super().clean()
        course = cleaned.get("course")
        subject = cleaned.get("subject")
        if course and subject and subject.course_id != course.id:
            self.add_error("subject", f"Subject '{subject.name}' belongs to '{subject.course.title}', not '{course.title}'.")
        return cleaned


class NoticeForm(StyledModelForm):
    class Meta:
        model = Notice
        fields = [
            "title", "exam_name", "category", "description", "issuing_authority",
            "official_url", "notice_date", "deadline", "status", "is_published", "is_verified",
        ]
        widgets = {
            "notice_date": forms.DateInput(attrs={"type": "date"}),
            "deadline": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_verified") and not cleaned.get("official_url"):
            self.add_error("official_url", "Official source URL is required before marking a notice as verified.")
        return cleaned


class CurrentAffairsForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    class Meta:
        model = CurrentAffairsArticle
        fields = ["title", "slug", "update_type", "subject_category", "summary", "content", "published_date", "pdf_resource", "is_published"]
        widgets = {
            "published_date": forms.DateInput(attrs={"type": "date"}),
            "summary": forms.Textarea(attrs={"rows": 2}),
            "content": forms.Textarea(attrs={"rows": 4}),
        }


class MockTestForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slug"].required = False

    class Meta:
        model = MockTest
        fields = [
            "title", "slug", "course", "category", "assigned_batches", "instructions",
            "duration_minutes", "passing_marks", "negative_marking_enabled",
            "default_negative_marks", "scheduled_start", "scheduled_end",
            "allow_retake", "is_published", "is_public_preview",
        ]
        widgets = {
            "instructions": forms.Textarea(attrs={"rows": 3}),
            "scheduled_start": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "scheduled_end": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def clean(self):
        cleaned = super().clean()
        dur = cleaned.get("duration_minutes")
        if dur is not None and dur < 1:
            self.add_error("duration_minutes", "Duration must be at least 1 minute.")
        passing = cleaned.get("passing_marks")
        if passing is not None and passing < 0:
            self.add_error("passing_marks", "Passing marks cannot be negative.")
        neg = cleaned.get("default_negative_marks")
        if neg is not None and neg < 0:
            self.add_error("default_negative_marks", "Negative marks cannot be negative.")
        s_start = cleaned.get("scheduled_start")
        s_end = cleaned.get("scheduled_end")
        if s_start and s_end and s_end <= s_start:
            self.add_error("scheduled_end", "Scheduled end must be after scheduled start.")
        return cleaned


class QuestionForm(StyledModelForm):
    class Meta:
        model = Question
        fields = [
            "subject_name", "topic_name", "difficulty", "question_text",
            "option_a", "option_b", "option_c", "option_d",
            "correct_option", "explanation", "marks", "negative_marks", "display_order",
        ]
        widgets = {
            "question_text": forms.Textarea(attrs={"rows": 2}),
            "option_a": forms.TextInput(attrs={"class": "form-control"}),
            "option_b": forms.TextInput(attrs={"class": "form-control"}),
            "option_c": forms.TextInput(attrs={"class": "form-control"}),
            "option_d": forms.TextInput(attrs={"class": "form-control"}),
            "explanation": forms.Textarea(attrs={"rows": 2}),
        }

    def clean(self):
        cleaned = super().clean()
        marks = cleaned.get("marks")
        if marks is not None and marks <= 0:
            self.add_error("marks", "Question marks must be greater than zero.")
        neg = cleaned.get("negative_marks")
        if neg is not None and neg < 0:
            self.add_error("negative_marks", "Negative marks cannot be negative.")
        return cleaned


class PublishedResultForm(StyledModelForm):
    class Meta:
        model = PublishedResult
        fields = ["student_name", "exam_name", "rank_or_score", "year", "course", "photo", "remarks", "is_verified", "consent_obtained", "is_published"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_published") and (not cleaned.get("is_verified") or not cleaned.get("consent_obtained")):
            raise forms.ValidationError("Both verification and student consent are required before publishing a result.")
        return cleaned


class AlumniForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["student"].required = False
        self.fields["student"].empty_label = "— External / Manual Entry (No Linked Student) —"
        self.fields["student"].queryset = StudentProfile.objects.select_related("user").order_by("full_name")
        self.fields["student_name"].required = False

    class Meta:
        model = Alumni
        fields = [
            "student", "student_name", "phone_number", "email",
            "course", "batch_label", "passing_year", "exam_cleared",
            "job_title", "organization", "job_category", "rank_or_roll",
            "photo", "poster_image", "testimonial_quote",
            "is_verified", "consent_obtained", "is_published", "is_featured",
        ]
        labels = {
            "student": "Link Existing Student (Marks as Alumni)",
            "poster_image": "Promotional Poster / Banner",
            "photo": "Student Passport / Profile Photo",
        }
        widgets = {
            "testimonial_quote": forms.Textarea(attrs={"rows": 2, "placeholder": "Optional student success message / quote"}),
            "passing_year": forms.NumberInput(attrs={"min": "1990", "max": "2050"}),
        }

    def clean_phone_number(self):
        raw = (self.cleaned_data.get("phone_number") or "").strip()
        if not raw:
            return ""
        return normalize_indian_mobile(raw)

    def clean_passing_year(self):
        yr = self.cleaned_data.get("passing_year")
        if yr is None or yr < 1990 or yr > 2050:
            raise forms.ValidationError("Enter a valid passing year between 1990 and 2050.")
        return yr

    def clean(self):
        cleaned = super().clean()
        stu = cleaned.get("student")
        name = (cleaned.get("student_name") or "").strip()
        if stu:
            if not name:
                cleaned["student_name"] = stu.full_name
            if not cleaned.get("phone_number") and stu.mobile:
                cleaned["phone_number"] = stu.mobile
            if not cleaned.get("email") and stu.user_id:
                cleaned["email"] = stu.user.email
            if not cleaned.get("course") and stu.course_interest_id:
                cleaned["course"] = stu.course_interest
        elif not name:
            self.add_error("student_name", "Enter the alumni's full name or select an existing student.")

        if cleaned.get("is_published") and (not cleaned.get("is_verified") or not cleaned.get("consent_obtained")):
            raise forms.ValidationError("Both verification and student consent are required before publishing on the homepage.")
        return cleaned


class ReminderSettingForm(StyledModelForm):
    class Meta:
        model = ReminderSetting
        fields = ["is_enabled", "send_time", "send_in_app", "send_email", "send_whatsapp", "send_sms"]
        widgets = {"send_time": forms.TimeInput(attrs={"type": "time"})}


class NotificationTemplateForm(StyledModelForm):
    ALLOWED_PLACEHOLDERS = {
        "student_name", "course_name", "batch_name", "subject_name",
        "topic", "class_date", "class_time", "mode", "location",
    }

    class Meta:
        model = NotificationTemplate
        fields = ["code", "name", "channel", "subject_template", "body_template", "is_active"]
        widgets = {"body_template": forms.Textarea(attrs={"rows": 8})}

    def _validate_placeholders(self, field_name: str):
        import string
        val = self.cleaned_data.get(field_name) or ""
        try:
            for _, field_key, _, _ in string.Formatter().parse(val):
                if field_key is not None and field_key not in self.ALLOWED_PLACEHOLDERS:
                    raise forms.ValidationError(
                        f"Unknown placeholder '{{{field_key}}}'. Allowed: {', '.join(sorted(self.ALLOWED_PLACEHOLDERS))}."
                    )
        except ValueError as exc:
            raise forms.ValidationError(f"Invalid template brace formatting: {exc}")
        return val

    def clean_subject_template(self):
        return self._validate_placeholders("subject_template")

    def clean_body_template(self):
        return self._validate_placeholders("body_template")


class MarketingCampaignForm(StyledModelForm):
    class Meta:
        model = MarketingCampaign
        fields = [
            "name", "campaign_type", "audience_segment", "target_course", "target_batch",
            "target_exam_keyword", "channel", "subject", "message_body",
            "whatsapp_template_name", "scheduled_for",
        ]
        widgets = {
            "message_body": forms.Textarea(attrs={"rows": 4}),
            "scheduled_for": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def clean(self):
        cleaned = super().clean()
        seg = cleaned.get("audience_segment")
        if seg == MarketingCampaign.AudienceSegment.COURSE_SPECIFIC and not cleaned.get("target_course"):
            self.add_error("target_course", "Select a target course for a Course-Specific campaign.")
        elif seg == MarketingCampaign.AudienceSegment.SELECTED_BATCH and not cleaned.get("target_batch"):
            self.add_error("target_batch", "Select a target batch for a Batch-Specific campaign.")
        elif seg == MarketingCampaign.AudienceSegment.EXAM_INTEREST and not (cleaned.get("target_exam_keyword") or "").strip():
            self.add_error("target_exam_keyword", "Enter an exam keyword for an Exam-Interest campaign.")
        return cleaned


class PaymentRecordForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["payment_plan"].required = False
        self.fields["course"].required = False
        self.fields["course"].empty_label = "Institute Admission / General"
        preserve = self.instance.payment_method if self.instance and self.instance.pk else None
        enabled = get_enabled_payment_methods(preserve_method=preserve)
        if enabled:
            self.fields["payment_method"].choices = enabled

    def clean_payment_plan(self):
        return self.cleaned_data.get("payment_plan") or (
            self.instance.payment_plan if self.instance and self.instance.pk else PaymentRecord.PaymentPlan.COURSE_LUMPSUM
        )

    class Meta:
        model = PaymentRecord
        fields = [
            "student", "enrolment", "course", "payment_plan", "coverage_label",
            "total_fee", "amount_paid", "payment_date", "payment_method",
            "payment_reference", "status", "notes",
        ]
        widgets = {
            "payment_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def clean(self):
        cleaned = super().clean()
        total = cleaned.get("total_fee")
        paid = cleaned.get("amount_paid")
        status = cleaned.get("status")
        student = cleaned.get("student")
        course = cleaned.get("course")
        enrolment = cleaned.get("enrolment")
        if total is not None and total <= 0:
            self.add_error("total_fee", "Total fee must be greater than zero.")
        if paid is not None and paid < 0:
            self.add_error("amount_paid", "Amount paid cannot be negative.")
        if total is not None and paid is not None and paid > total:
            self.add_error("amount_paid", "Amount paid cannot exceed total fee.")
        if status == PaymentRecord.Status.PAID and total is not None and paid is not None and paid < total:
            self.add_error("status", "Status cannot be Paid when Amount Paid is less than Total Fee (choose Partial instead).")
        if status == PaymentRecord.Status.PARTIAL and (paid is None or paid <= 0):
            self.add_error("amount_paid", "Partial payment requires Amount Paid greater than zero.")
        if enrolment:
            if student and enrolment.student_id != student.id:
                self.add_error("enrolment", "Selected enrolment does not belong to the chosen student.")
            if course and enrolment.course_id != course.id:
                self.add_error("enrolment", "Selected enrolment belongs to a different course.")
        return cleaned


MONTH_CHOICES = [
    (1, "January"), (2, "February"), (3, "March"), (4, "April"),
    (5, "May"), (6, "June"), (7, "July"), (8, "August"),
    (9, "September"), (10, "October"), (11, "November"), (12, "December"),
]


class MonthlyPaymentForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        enabled = get_enabled_payment_methods()
        if enabled:
            self.fields["payment_method"].choices = enabled

    student = forms.ModelChoiceField(
        queryset=StudentProfile.objects.filter(is_active=True).order_by("full_name"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    course = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_active=True).order_by("title"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    start_month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        initial=lambda: timezone.localdate().month,
        label="Starting Fee Month",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    start_year = forms.IntegerField(
        min_value=2020,
        max_value=2050,
        initial=lambda: timezone.localdate().year,
        label="Starting Year",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    months_count = forms.IntegerField(
        min_value=1,
        max_value=36,
        initial=1,
        label="Months Covered (e.g., 1, 3-4 arrears, 12 for 1 Year)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    monthly_fee = forms.DecimalField(
        required=False,
        min_value=1,
        max_digits=10,
        decimal_places=2,
        label="Fee Per Month (INR)",
        help_text="Pre-filled from Institute Settings if configured.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )

    def clean_monthly_fee(self):
        fee = self.cleaned_data.get("monthly_fee")
        if fee is None:
            fee = SiteSetting.get_solo().default_monthly_fee
        if not fee or fee <= 0:
            raise forms.ValidationError("Enter a monthly fee or set a default Monthly Fee in Institute Settings.")
        return fee
    amount_paid = forms.DecimalField(
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="Total Amount Paid Now (INR)",
        help_text="Leave blank to collect full amount (Monthly Fee x Months Covered).",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )
    payment_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}),
    )
    payment_method = forms.ChoiceField(
        choices=PaymentRecord.Method.choices,
        initial=PaymentRecord.Method.CASH,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    payment_reference = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Google Pay / PhonePe / UPI Ref (optional)"}),
    )
    window_start_day = forms.IntegerField(
        min_value=15,
        max_value=31,
        initial=25,
        label="Window Start Day (Last Week)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    next_month_due_day = forms.IntegerField(
        min_value=1,
        max_value=15,
        initial=7,
        label="Next-Month Due Day (First Week)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional notes"}),
    )


class GenerateMonthlyDueForm(forms.Form):
    course = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_active=True).order_by("title"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    student = forms.ModelChoiceField(
        queryset=StudentProfile.objects.filter(is_active=True).order_by("full_name"),
        required=False,
        empty_label="All Active Enrolled Students in Course",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    billing_month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        initial=lambda: timezone.localdate().month,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    billing_year = forms.IntegerField(
        min_value=2020,
        max_value=2050,
        initial=lambda: timezone.localdate().year,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    monthly_fee = forms.DecimalField(
        required=False,
        min_value=1,
        max_digits=10,
        decimal_places=2,
        label="Monthly Fee (INR)",
        help_text="Pre-filled from Institute Settings if configured.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
    )

    def clean_monthly_fee(self):
        fee = self.cleaned_data.get("monthly_fee")
        if fee is None:
            fee = SiteSetting.get_solo().default_monthly_fee
        if not fee or fee <= 0:
            raise forms.ValidationError("Enter a monthly fee or set a default Monthly Fee in Institute Settings.")
        return fee
    window_start_day = forms.IntegerField(
        min_value=15,
        max_value=31,
        initial=25,
        label="Window Opens Day (Last Week)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    next_month_due_day = forms.IntegerField(
        min_value=1,
        max_value=15,
        initial=7,
        label="Grace Due Day (Next Month First Week)",
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )


def _clean_whatsapp_digits(raw: str) -> str:
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) == 10 and digits[0] in "6789":
        return f"91{digits}"
    return digits


class SiteSettingForm(StyledModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for fname in ("hero_title", "hero_subtitle", "about_mission", "default_admission_fee", "default_monthly_fee"):
            if fname in self.fields:
                self.fields[fname].required = False

    def clean_hero_title(self):
        return self.cleaned_data.get("hero_title") or (self.instance.hero_title if self.instance else "")

    def clean_hero_subtitle(self):
        return self.cleaned_data.get("hero_subtitle") or (self.instance.hero_subtitle if self.instance else "")

    def clean_about_mission(self):
        return self.cleaned_data.get("about_mission") or (self.instance.about_mission if self.instance else "")

    def clean_default_admission_fee(self):
        val = self.cleaned_data.get("default_admission_fee")
        if val is None:
            return self.instance.default_admission_fee if self.instance else 0
        if val < 0:
            raise forms.ValidationError("Default admission fee cannot be negative.")
        return val

    def clean_default_monthly_fee(self):
        val = self.cleaned_data.get("default_monthly_fee")
        if val is None:
            return self.instance.default_monthly_fee if self.instance else 0
        if val < 0:
            raise forms.ValidationError("Default monthly fee cannot be negative.")
        return val

    def clean_whatsapp_number(self):
        return _clean_whatsapp_digits(self.cleaned_data.get("whatsapp_number", ""))

    class Meta:
        model = SiteSetting
        fields = [
            "institute_name", "tagline", "descriptor", "logo", "favicon",
            "default_admission_fee", "default_monthly_fee", "billing_start_date",
            "location_label", "contact_phone", "contact_email", "whatsapp_number",
            "office_hours", "contact_verified", "about_summary",
            "hero_title", "hero_subtitle", "about_mission",
            "youtube_url", "telegram_url", "facebook_url",
        ]
        labels = {
            "default_admission_fee": "Default One-Time Admission Fee (INR)",
            "default_monthly_fee": "Default Monthly Tuition Fee (INR)",
            "billing_start_date": "Monthly Billing Start Date (Auto-Generates From 25th After This Date)",
            "office_hours": "Office Hours (Set by Admin)",
        }
        widgets = {
            "default_admission_fee": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "default_monthly_fee": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "billing_start_date": forms.DateInput(attrs={"type": "date"}),
            "office_hours": forms.TextInput(attrs={"placeholder": "e.g., Mon - Sat, 08:00 AM - 07:00 PM IST"}),
            "about_summary": forms.Textarea(attrs={"rows": 3}),
            "hero_subtitle": forms.Textarea(attrs={"rows": 3}),
            "about_mission": forms.Textarea(attrs={"rows": 3}),
        }


class SiteFeeSettingsForm(StyledModelForm):
    def clean_default_admission_fee(self):
        val = self.cleaned_data.get("default_admission_fee")
        if val is not None and val < 0:
            raise forms.ValidationError("Default admission fee cannot be negative.")
        return val

    def clean_default_monthly_fee(self):
        val = self.cleaned_data.get("default_monthly_fee")
        if val is not None and val < 0:
            raise forms.ValidationError("Default monthly fee cannot be negative.")
        return val

    class Meta:
        model = SiteSetting
        fields = ["default_admission_fee", "default_monthly_fee", "billing_start_date"]
        labels = {
            "default_admission_fee": "Default One-Time Admission Fee (INR)",
            "default_monthly_fee": "Default Monthly Tuition Fee (INR)",
            "billing_start_date": "Monthly Billing Start Date (Auto-Generates From 25th After This Date)",
        }
        widgets = {
            "default_admission_fee": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "default_monthly_fee": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
            "billing_start_date": forms.DateInput(attrs={"type": "date"}),
        }


class SitePaymentSwitchesForm(forms.ModelForm):
    """Admin toggle switches controlling which payment options are active across Student & Desk portals."""

    class Meta:
        model = SiteSetting
        fields = [
            "razorpay_enabled",
            "enable_google_pay",
            "enable_phonepe",
            "enable_upi",
            "enable_bank_transfer",
            "enable_cash",
            "enable_cheque",
        ]
        labels = {
            "razorpay_enabled": "Razorpay Online Gateway (Home Checkout)",
            "enable_google_pay": "Google Pay (GPay)",
            "enable_phonepe": "PhonePe",
            "enable_upi": "Other UPI / QR",
            "enable_bank_transfer": "Bank Transfer / NEFT / IMPS",
            "enable_cash": "Offline Cash (Institute Desk)",
            "enable_cheque": "Offline Cheque (Institute Desk)",
        }
        widgets = {
            name: forms.CheckboxInput(attrs={"class": "form-check-input", "role": "switch"})
            for name in [
                "razorpay_enabled",
                "enable_google_pay",
                "enable_phonepe",
                "enable_upi",
                "enable_bank_transfer",
                "enable_cash",
                "enable_cheque",
            ]
        }


class SiteRazorpayForm(StyledModelForm):
    """Merchant Razorpay API Keys and linked bank settlement account reference."""

    def clean_razorpay_key_id(self):
        return (self.cleaned_data.get("razorpay_key_id") or "").strip()

    def clean_razorpay_key_secret(self):
        val = (self.cleaned_data.get("razorpay_key_secret") or "").strip()
        if not val and self.instance and self.instance.razorpay_key_secret:
            return self.instance.razorpay_key_secret
        return val

    def clean_razorpay_webhook_secret(self):
        val = (self.cleaned_data.get("razorpay_webhook_secret") or "").strip()
        if not val and self.instance and self.instance.razorpay_webhook_secret:
            return self.instance.razorpay_webhook_secret
        return val

    def clean_settlement_account_masked(self):
        raw = (self.cleaned_data.get("settlement_account_masked") or "").strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) > 4:
            return f"XXXX{digits[-4:]}"
        return raw.upper()

    def clean_settlement_ifsc(self):
        return (self.cleaned_data.get("settlement_ifsc") or "").strip().upper()

    class Meta:
        model = SiteSetting
        fields = [
            "razorpay_enabled",
            "razorpay_key_id",
            "razorpay_key_secret",
            "razorpay_webhook_secret",
            "razorpay_account_label",
            "settlement_bank_name",
            "settlement_account_masked",
            "settlement_ifsc",
            "settlement_upi_id",
        ]
        labels = {
            "razorpay_enabled": "Enable Razorpay Online Payments",
            "razorpay_key_id": "Razorpay API Key ID",
            "razorpay_key_secret": "Razorpay API Key Secret (leave blank to keep existing)",
            "razorpay_webhook_secret": "Razorpay Webhook Secret (leave blank to keep existing)",
            "razorpay_account_label": "Beneficiary / Business Name",
            "settlement_bank_name": "Linked Bank Name",
            "settlement_account_masked": "Bank Account # (auto-masked to last 4 digits)",
            "settlement_ifsc": "Bank IFSC Code",
            "settlement_upi_id": "Merchant Business UPI ID (Optional)",
        }
        widgets = {
            "razorpay_key_id": forms.TextInput(attrs={"placeholder": "rzp_live_... or rzp_test_..."}),
            "razorpay_key_secret": forms.PasswordInput(render_value=False, attrs={"placeholder": "Enter Key Secret"}),
            "razorpay_webhook_secret": forms.PasswordInput(render_value=False, attrs={"placeholder": "Enter Webhook Secret"}),
            "razorpay_account_label": forms.TextInput(attrs={"placeholder": "AMBITION Government Job Academy"}),
            "settlement_bank_name": forms.TextInput(attrs={"placeholder": "e.g., State Bank of India"}),
            "settlement_account_masked": forms.TextInput(attrs={"placeholder": "e.g., XXXX1234"}),
            "settlement_ifsc": forms.TextInput(attrs={"placeholder": "e.g., SBIN0001234"}),
            "settlement_upi_id": forms.TextInput(attrs={"placeholder": "e.g., ambitionacademy@sbi"}),
        }


class SiteBrandingForm(StyledModelForm):
    class Meta:
        model = SiteSetting
        fields = ["institute_name", "tagline", "descriptor", "logo", "favicon"]


class SiteContactForm(StyledModelForm):
    def clean_whatsapp_number(self):
        return _clean_whatsapp_digits(self.cleaned_data.get("whatsapp_number", ""))

    class Meta:
        model = SiteSetting
        fields = ["contact_phone", "contact_email", "whatsapp_number", "location_label", "office_hours", "contact_verified"]
        labels = {"office_hours": "Office Hours (Set by Admin)"}
        widgets = {"office_hours": forms.TextInput(attrs={"placeholder": "e.g., Mon - Sat, 08:00 AM - 07:00 PM IST"})}


class SiteHomepageContentForm(StyledModelForm):
    class Meta:
        model = SiteSetting
        fields = ["hero_title", "hero_subtitle", "about_summary", "about_mission"]
        widgets = {
            "hero_subtitle": forms.Textarea(attrs={"rows": 3}),
            "about_summary": forms.Textarea(attrs={"rows": 3}),
            "about_mission": forms.Textarea(attrs={"rows": 3}),
        }


class SiteSocialLinksForm(StyledModelForm):
    class Meta:
        model = SiteSetting
        fields = ["youtube_url", "telegram_url", "facebook_url"]


class FAQForm(StyledModelForm):
    class Meta:
        model = FAQ
        fields = ["question", "answer", "category", "display_order", "is_published"]
        widgets = {"answer": forms.Textarea(attrs={"rows": 3})}


class TestimonialForm(StyledModelForm):
    class Meta:
        model = Testimonial
        fields = ["student_name", "exam_name", "quote", "photo", "is_verified", "consent_obtained", "is_published"]
        widgets = {"quote": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_published") and (not cleaned.get("is_verified") or not cleaned.get("consent_obtained")):
            raise forms.ValidationError("Both verification and student consent are required before publishing a testimonial.")
        return cleaned
