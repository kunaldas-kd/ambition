"""Core models: institutions, site settings, FAQs, verified testimonials, and audit logging."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils.text import slugify

from core.validators import validate_favicon_file, validate_image_file


class TimeStampedModel(models.Model):
    """Abstract base model adding created_at and updated_at timestamps."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Institution(TimeStampedModel):
    """Coaching institution / branch whose registered admin email is used for reminders and campaigns."""

    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    admin_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="administered_institution",
    )
    sender_email = models.EmailField(
        help_text="Registered admin email used as the sender/reply-to address for reminders and campaigns."
    )
    contact_phone = models.CharField(max_length=30, blank=True)
    location_label = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:170] or "institution"
            slug = base
            idx = 1
            while Institution.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{idx}"
                idx += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def get_from_email(self) -> str:
        if self.sender_email:
            return f"{self.name} <{self.sender_email}>"
        return getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@ambitionacademy.example")

    def __str__(self) -> str:
        return f"{self.name} ({self.sender_email})"


class SiteSetting(TimeStampedModel):
    """Institute-wide configurable site details and integration settings."""

    institute_name = models.CharField(max_length=150, default="AMBITION Government Job Academy")
    tagline = models.CharField(max_length=180, default="Your Dream. Our Guidance.")
    descriptor = models.CharField(max_length=180, default="Government Competitive Exam Preparation")
    logo = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        validators=[validate_image_file],
        help_text="Official AMBITION logo (PNG, JPG, or WEBP, max 5 MB).",
    )
    favicon = models.ImageField(
        upload_to="branding/",
        blank=True,
        null=True,
        validators=[validate_favicon_file],
        help_text="Optional browser tab icon (PNG, ICO, JPG, WEBP).",
    )
    location_label = models.CharField(
        max_length=255,
        default="Rajabhatkhawa, Alipurduar, West Bengal, India",
    )
    contact_phone = models.CharField(max_length=30, blank=True)
    contact_email = models.EmailField(blank=True)
    whatsapp_number = models.CharField(
        max_length=20,
        blank=True,
        help_text="Digits with country code, e.g., 919876543210. Leave blank if not configured.",
    )
    office_hours = models.CharField(
        max_length=120,
        blank=True,
        default="",
        help_text="Must be set by Admin (e.g., Mon - Sat, 08:00 AM - 07:00 PM IST).",
    )
    contact_verified = models.BooleanField(
        default=True,
        help_text="Mark True once real institute phone/email/address are verified.",
    )
    show_demo_banner = models.BooleanField(default=False)
    demo_disclaimer = models.TextField(blank=True, default="")
    about_summary = models.TextField(
        default=(
            "AMBITION Government Job Academy provides structured coaching, digital syllabi, "
            "updated study materials, and timed mock test practice for central and state competitive exams."
        )
    )
    hero_title = models.CharField(
        max_length=200,
        default="Structured Coaching for All Government Competitive Exams",
    )
    hero_subtitle = models.TextField(
        default=(
            "Prepare systematically for Railway (RRB), SSC, Banking, West Bengal State Recruitment, "
            "UPSC Foundation, Defence, and Teaching examinations with digital syllabi, curated notes, and timed mock tests."
        )
    )
    about_mission = models.TextField(
        default=(
            "AMBITION combines structured classroom and online instruction with a digital-first academic platform: "
            "versioned course syllabi, curated study materials, automated next-day class reminders, and realistic timed mock tests."
        )
    )
    youtube_url = models.URLField(blank=True)
    telegram_url = models.URLField(blank=True)
    facebook_url = models.URLField(blank=True)
    default_admission_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Default one-time Admission Fee (INR) pre-filled when adding or converting a student.",
    )
    default_monthly_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Default Monthly Tuition Fee (INR) pre-filled in fee collection and due schedules.",
    )
    billing_start_date = models.DateField(
        null=True,
        blank=True,
        help_text="Monthly billing starts after this date; generated dues automatically open on the 25th of each month.",
    )
    razorpay_enabled = models.BooleanField(
        default=True,
        help_text="Enable online fee payments via Razorpay.",
    )
    enable_cash = models.BooleanField(
        default=True,
        help_text="Allow Offline — Cash payments at Institute Desk.",
    )
    enable_google_pay = models.BooleanField(
        default=True,
        help_text="Allow Online — Google Pay (GPay) payments.",
    )
    enable_phonepe = models.BooleanField(
        default=True,
        help_text="Allow Online — PhonePe payments.",
    )
    enable_upi = models.BooleanField(
        default=True,
        help_text="Allow Online — Other UPI / QR payments.",
    )
    enable_bank_transfer = models.BooleanField(
        default=True,
        help_text="Allow Online — Bank Transfer / NEFT / IMPS payments.",
    )
    enable_cheque = models.BooleanField(
        default=True,
        help_text="Allow Offline — Cheque payments.",
    )
    razorpay_key_id = models.CharField(
        max_length=120,
        blank=True,
        help_text="Razorpay API Key ID (e.g., rzp_live_... or rzp_test_...).",
    )
    razorpay_key_secret = models.CharField(
        max_length=180,
        blank=True,
        help_text="Razorpay API Key Secret (kept hidden after saving).",
    )
    razorpay_webhook_secret = models.CharField(
        max_length=180,
        blank=True,
        help_text="Razorpay Webhook Secret for server-to-server payment settlement confirmation.",
    )
    razorpay_account_label = models.CharField(
        max_length=150,
        blank=True,
        help_text="Beneficiary / Merchant Legal Name linked with Razorpay.",
    )
    settlement_bank_name = models.CharField(
        max_length=120,
        blank=True,
        help_text="Bank name where Razorpay settles funds (e.g., State Bank of India, HDFC Bank).",
    )
    settlement_account_masked = models.CharField(
        max_length=40,
        blank=True,
        help_text="Last 4 digits or masked Bank Account # linked to Razorpay (e.g., XXXX1234).",
    )
    settlement_ifsc = models.CharField(
        max_length=20,
        blank=True,
        help_text="IFSC code of your Razorpay settlement bank branch.",
    )
    settlement_upi_id = models.CharField(
        max_length=120,
        blank=True,
        help_text="Merchant UPI ID / VPA linked to Razorpay (optional).",
    )
    is_setup_completed = models.BooleanField(default=False)

    class Meta:
        verbose_name = "Site Setting"
        verbose_name_plural = "Site Settings"

    @property
    def has_logo(self) -> bool:
        return bool(self.logo and self.logo.name)

    @classmethod
    def get_solo(cls) -> "SiteSetting":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return self.institute_name


class FAQ(TimeStampedModel):
    """Frequently Asked Questions for public visitors and applicants."""

    question = models.CharField(max_length=280)
    answer = models.TextField()
    category = models.CharField(max_length=80, default="General")
    display_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True, db_index=True)
    is_demo = models.BooleanField(default=False)

    class Meta:
        ordering = ["display_order", "id"]
        verbose_name = "FAQ"
        verbose_name_plural = "FAQs"

    def __str__(self) -> str:
        return self.question


class Testimonial(TimeStampedModel):
    """Student testimonials published only after verification and explicit consent."""

    student_name = models.CharField(max_length=120)
    exam_name = models.CharField(max_length=120)
    quote = models.TextField()
    photo = models.ImageField(upload_to="testimonials/", blank=True, null=True)
    is_verified = models.BooleanField(default=False)
    consent_obtained = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False, db_index=True)
    is_demo = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_testimonials",
    )

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_eligible_for_public(self) -> bool:
        return self.is_published and self.is_verified and self.consent_obtained

    def __str__(self) -> str:
        return f"{self.student_name} - {self.exam_name}"


class AuditLog(models.Model):
    """Audit trail for administrative and security-relevant actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=100, db_index=True)
    target_model = models.CharField(max_length=100, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    summary = models.TextField()
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def record(cls, request_or_user, action: str, summary: str, target_model: str = "", target_id: str = ""):
        user = None
        ip = None
        if hasattr(request_or_user, "user"):
            user = request_or_user.user if request_or_user.user.is_authenticated else None
            ip = request_or_user.META.get("REMOTE_ADDR")
        elif request_or_user is not None:
            user = request_or_user
        return cls.objects.create(
            actor=user,
            action=action,
            target_model=target_model,
            target_id=str(target_id),
            summary=summary,
            ip_address=ip,
        )

    def __str__(self) -> str:
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {self.action}"
