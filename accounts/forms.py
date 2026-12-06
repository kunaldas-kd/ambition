"""Authentication, registration, and profile forms for AMBITION."""
from django import forms
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password

from core.validators import normalize_indian_mobile, validate_image_file
from courses.models import Course

from .models import User


class StudentRegistrationForm(forms.Form):
    """Public student registration with privacy acknowledgement and optional marketing consent."""

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Enter your full name"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "you@example.com"}),
    )
    mobile_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "10-digit Indian mobile number"}),
    )
    course_interest = forms.ModelChoiceField(
        queryset=Course.objects.filter(is_published=True, is_active=True),
        required=False,
        empty_label="Select interested course (optional)",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Minimum 8 characters"}),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Re-enter password"}),
    )
    privacy_acknowledged = forms.BooleanField(
        required=True,
        label="I acknowledge the Privacy Policy and Terms of Service.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    marketing_opt_in = forms.BooleanField(
        required=False,
        label="I opt in to receive promotional course & mock test updates (optional; can unsubscribe anytime).",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_full_name(self):
        name = self.cleaned_data["full_name"].strip()
        if not name:
            raise forms.ValidationError("Please enter your full name.")
        return name

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_mobile_number(self):
        return normalize_indian_mobile(self.cleaned_data["mobile_number"])

    def clean_whatsapp_number(self):
        val = (self.cleaned_data.get("whatsapp_number") or "").strip()
        if not val:
            return ""
        return normalize_indian_mobile(val)

    def clean_password(self):
        pw = self.cleaned_data["password"]
        validate_password(pw)
        return pw

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get("password")
        cpw = cleaned.get("confirm_password")
        if pw and cpw and pw != cpw:
            self.add_error("confirm_password", "Passwords do not match.")
        return cleaned


class AdminRegistrationForm(forms.Form):
    """AMBITION Administrator registration form; admin email becomes AMBITION's sender email."""

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Administrator full name"}),
    )
    email = forms.EmailField(
        help_text="This admin email will be used as AMBITION's sender and reply-to address for reminders, campaigns, and notices.",
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "admin@ambitionacademy.in"}),
    )
    mobile_number = forms.CharField(
        max_length=15,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "10-digit Indian mobile number"}),
    )
    whatsapp_number = forms.CharField(
        max_length=20,
        required=False,
        help_text="Official AMBITION WhatsApp number (optional, e.g., 9198XXXXXXXX).",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "9198XXXXXXXX (optional)"}),
    )
    location_label = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Full AMBITION center address"}),
    )
    logo = forms.ImageField(
        required=False,
        validators=[validate_image_file],
        help_text="Upload official AMBITION logo (PNG, JPG, WEBP).",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": "image/*"}),
    )
    about_summary = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "Brief overview of AMBITION Government Job Academy (optional)"}),
    )
    registration_code = forms.CharField(
        required=False,
        help_text="Required if ADMIN_REGISTRATION_CODE is configured on the server.",
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Invite code (if configured)"}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Minimum 8 characters"}),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Re-enter password"}),
    )
    privacy_acknowledged = forms.BooleanField(
        required=True,
        label="I confirm authorization to administer AMBITION Government Job Academy and accept the Privacy Policy.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def clean_full_name(self):
        val = self.cleaned_data["full_name"].strip()
        if not val:
            raise forms.ValidationError("Enter administrator full name.")
        return val

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_mobile_number(self):
        return normalize_indian_mobile(self.cleaned_data["mobile_number"])

    def clean_whatsapp_number(self):
        val = (self.cleaned_data.get("whatsapp_number") or "").strip()
        if not val:
            return ""
        return normalize_indian_mobile(val)

    def clean_password(self):
        pw = self.cleaned_data["password"]
        validate_password(pw)
        return pw

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get("password")
        cpw = cleaned.get("confirm_password")
        if pw and cpw and pw != cpw:
            self.add_error("confirm_password", "Passwords do not match.")

        configured_code = getattr(settings, "ADMIN_REGISTRATION_CODE", "").strip()
        if configured_code and cleaned.get("registration_code") != configured_code:
            self.add_error("registration_code", "Invalid admin registration code.")
        return cleaned


class LoginForm(forms.Form):
    """Email and password login form with clean error handling."""

    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "Email address", "autofocus": True}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "Password"}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        email = (cleaned.get("email") or "").strip().lower()
        password = cleaned.get("password") or ""
        if email and password:
            matched_user = User.objects.filter(email__iexact=email).first()
            login_identifier = matched_user.email if matched_user else email
            user = authenticate(self.request, username=login_identifier, password=password)
            if user is None:
                raise forms.ValidationError("Invalid email address or password.")
            if not user.is_active:
                raise forms.ValidationError("This account has been deactivated. Contact the institute administrator.")
            self.user_cache = user
        return cleaned

    def get_user(self):
        return self.user_cache
