"""Server-validated admission enquiry form."""
from django import forms

from core.validators import normalize_indian_mobile
from courses.models import Category, Course

from .models import Enquiry


class PublicEnquiryForm(forms.ModelForm):
    """Public admission enquiry form enforcing server-side validation and consent."""

    interested_exam = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "list": "exam-options",
                "placeholder": "e.g., RRB NTPC, SSC CGL, WBPSC, IBPS PO, Other",
            }
        ),
    )
    preferred_course = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_published=True, is_active=True),
        required=False,
        empty_label="Not sure yet (Recommend a course)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    consent_given = forms.BooleanField(
        required=True,
        label="I consent to AMBITION contacting me regarding this admission enquiry and accept the Privacy Policy.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    marketing_opt_in = forms.BooleanField(
        required=False,
        label="Also notify me about upcoming free demo classes, new batches, and mock tests (optional).",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    class Meta:
        model = Enquiry
        fields = [
            "student_name",
            "mobile_number",
            "email",
            "interested_exam",
            "preferred_course",
            "learning_mode",
            "message",
            "consent_given",
        ]
        widgets = {
            "student_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "Full name"}),
            "mobile_number": forms.TextInput(attrs={"class": "form-control", "placeholder": "10-digit mobile number"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "Email (optional)"}),
            "learning_mode": forms.Select(attrs={"class": "form-select"}),
            "message": forms.Textarea(
                attrs={"class": "form-control", "rows": 3, "placeholder": "Questions about batch timing, fees, or syllabus (optional)"}
            ),
        }

    def clean_student_name(self):
        name = self.cleaned_data["student_name"].strip()
        if not name:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_mobile_number(self):
        return normalize_indian_mobile(self.cleaned_data["mobile_number"])

    def clean_interested_exam(self):
        val = self.cleaned_data["interested_exam"].strip()
        if not val:
            raise forms.ValidationError("Please select or enter an examination.")
        return val

    def clean_message(self):
        return (self.cleaned_data.get("message") or "").strip()[:1000]
