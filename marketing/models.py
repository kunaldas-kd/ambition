"""Marketing campaign, communication consent, opt-out, and recipient log models."""
import uuid

from django.conf import settings
from django.db import models
from django.utils.text import slugify

from core.models import TimeStampedModel


class CommunicationConsent(TimeStampedModel):
    """Channel-specific promotional consent and opt-out registry (separate from class reminders)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketing_consents",
    )
    enquiry = models.ForeignKey(
        "admissions.Enquiry",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketing_consents",
    )
    contact_name = models.CharField(max_length=150)
    email = models.EmailField(blank=True, db_index=True)
    mobile_number = models.CharField(max_length=15, blank=True, db_index=True)
    allow_email = models.BooleanField(default=False)
    allow_whatsapp = models.BooleanField(default=False)
    allow_sms = models.BooleanField(default=False)
    opted_out = models.BooleanField(default=False, db_index=True)
    opted_out_at = models.DateTimeField(null=True, blank=True)
    consent_source = models.CharField(max_length=100, default="web_registration")
    unsubscribe_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ["-updated_at"]

    def allows_channel(self, channel: str) -> bool:
        if self.opted_out:
            return False
        if channel == MarketingCampaign.Channel.EMAIL:
            return self.allow_email and bool(self.email)
        if channel == MarketingCampaign.Channel.WHATSAPP:
            return self.allow_whatsapp and bool(self.mobile_number)
        if channel == MarketingCampaign.Channel.SMS:
            return self.allow_sms and bool(self.mobile_number)
        return False

    def address_for_channel(self, channel: str) -> str:
        if channel == MarketingCampaign.Channel.EMAIL:
            return self.email.strip()
        return self.mobile_number.strip()

    def __str__(self) -> str:
        status = "Opted Out" if self.opted_out else "Active Consent"
        return f"{self.contact_name} ({status})"


class MarketingCampaign(TimeStampedModel):
    """Promotional and admission campaign builder with strict consent & simulation support."""

    class CampaignType(models.TextChoices):
        NEW_BATCH_ADMISSION = "new_batch_admission", "New Batch Admission"
        NEW_COURSE_LAUNCH = "new_course_launch", "New Course Launch"
        FREE_DEMO_CLASS = "free_demo_class", "Free Demo Class"
        ADMISSION_DEADLINE = "admission_deadline", "Admission Deadline"
        SPECIAL_OFFER = "special_offer", "Special Offers & Discounts"
        UPCOMING_MOCK_TEST = "upcoming_mock_test", "Upcoming Mock Tests"
        EXAM_PREP_CAMPAIGN = "exam_prep_campaign", "Government Exam Preparation"
        FESTIVAL_GREETING = "festival_greeting", "Festival Greetings"
        COURSE_PROMOTION = "course_promotion", "Course-Specific Promotion"
        ENQUIRY_FOLLOWUP = "enquiry_followup", "Follow-up for Interested Enquiries"

    class AudienceSegment(models.TextChoices):
        EXISTING_STUDENTS = "existing_students", "Existing Students"
        PROSPECTIVE_ENQUIRIES = "prospective_enquiries", "Prospective / Previous Enquiries"
        INTERESTED_ENQUIRIES = "interested_enquiries", "Interested Enquiries Only"
        COURSE_SPECIFIC = "course_specific", "Course-Specific Audience"
        EXAM_INTEREST = "exam_interest", "Examination-Interest Group"
        SELECTED_BATCH = "selected_batch", "Selected Batch Students"
        ALL_OPTED_IN = "all_opted_in", "All Opted-In Contacts"

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp Cloud API"
        SMS = "sms", "SMS Gateway"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        SCHEDULED = "scheduled", "Scheduled"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        PARTIALLY_FAILED = "partially_failed", "Partially Failed"
        FAILED = "failed", "Failed"
        PAUSED = "paused", "Paused"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=180)
    institution = models.ForeignKey(
        "core.Institution",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="campaigns",
    )
    campaign_type = models.CharField(max_length=40, choices=CampaignType.choices)
    audience_segment = models.CharField(max_length=40, choices=AudienceSegment.choices)
    target_course = models.ForeignKey(
        "courses.Course",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketing_campaigns",
    )
    target_batch = models.ForeignKey(
        "academics.Batch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="marketing_campaigns",
    )
    target_exam_keyword = models.CharField(max_length=120, blank=True)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.EMAIL)
    subject = models.CharField(max_length=200, blank=True)
    message_body = models.TextField()
    whatsapp_template_name = models.CharField(
        max_length=120,
        blank=True,
        help_text="Approved WhatsApp Business template name when using WhatsApp Cloud API.",
    )
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    is_simulation = models.BooleanField(
        default=True,
        help_text="True when executed in simulation/dry-run mode without live external API credentials.",
    )
    total_targeted = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    click_count = models.PositiveIntegerField(default=0)
    enquiry_response_count = models.PositiveIntegerField(default=0)
    tracking_slug = models.SlugField(max_length=100, unique=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_campaigns",
    )

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.tracking_slug:
            base = slugify(self.name)[:40] or "campaign"
            self.tracking_slug = f"{base}-{uuid.uuid4().hex[:6]}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.get_status_display()})"


class CampaignRecipient(TimeStampedModel):
    """Per-recipient delivery record preventing duplicate sends within a campaign."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        SIMULATED = "simulated", "Simulated (Dry Run)"
        FAILED = "failed", "Failed"
        SKIPPED_OPT_OUT = "skipped_opt_out", "Skipped (Opted Out / No Consent)"

    campaign = models.ForeignKey(
        MarketingCampaign,
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    consent = models.ForeignKey(
        CommunicationConsent,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="campaign_deliveries",
    )
    recipient_name = models.CharField(max_length=150)
    recipient_address = models.CharField(max_length=150)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    provider_response = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "recipient_address"],
                name="uniq_campaign_recipient_address",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.campaign.name} -> {self.recipient_address} [{self.get_status_display()}]"
