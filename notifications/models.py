"""Class reminder settings, user notification preferences, templates, and delivery logs."""
from datetime import time

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


DEFAULT_CLASS_REMINDER_BODY = """AMBITION GOVERNMENT JOB ACADEMY

Hello {student_name},

This is a reminder for your class tomorrow.

Course: {course_name}
Batch: {batch_name}
Subject: {subject_name}
Topic: {topic}
Date: {class_date}
Time: {class_time}
Mode: {mode}
Location: {location}

Please attend on time.

Best wishes,
AMBITION"""


class ReminderSetting(TimeStampedModel):
    """Global automated next-day class reminder configuration."""

    is_enabled = models.BooleanField(default=True)
    send_time = models.TimeField(
        default=time(19, 0),
        help_text="Daily send time in Asia/Kolkata (IST) for next-day class reminders.",
    )
    send_email = models.BooleanField(default=True)
    send_whatsapp = models.BooleanField(default=True)
    send_sms = models.BooleanField(default=False)
    send_in_app = models.BooleanField(default=True)
    last_run_date = models.DateField(null=True, blank=True)

    @classmethod
    def get_solo(cls) -> "ReminderSetting":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        status = "Enabled" if self.is_enabled else "Disabled"
        return f"Next-Day Class Reminders ({status} at {self.send_time.strftime('%H:%M')} IST)"


class NotificationPreference(TimeStampedModel):
    """Per-user channel preferences for academic/class reminders (separate from marketing)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    class_reminder_email = models.BooleanField(default=True)
    class_reminder_whatsapp = models.BooleanField(default=True)
    class_reminder_sms = models.BooleanField(default=False)
    class_reminder_in_app = models.BooleanField(default=True)
    whatsapp_number = models.CharField(max_length=15, blank=True)

    @classmethod
    def for_user(cls, user) -> "NotificationPreference":
        pref, _ = cls.objects.get_or_create(user=user)
        return pref

    def __str__(self) -> str:
        return f"Notification Preferences: {self.user.display_name}"


class NotificationTemplate(TimeStampedModel):
    """Configurable message template per channel."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp"
        SMS = "sms", "SMS"
        IN_APP = "in_app", "In-App"

    code = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    channel = models.CharField(max_length=20, choices=Channel.choices)
    subject_template = models.CharField(
        max_length=200,
        blank=True,
        default="AMBITION Class Reminder: {subject_name} Tomorrow ({class_date})",
    )
    body_template = models.TextField(default=DEFAULT_CLASS_REMINDER_BODY)
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return f"{self.name} ({self.get_channel_display()})"


class NotificationLog(TimeStampedModel):
    """Auditable delivery and status log for every reminder/notification attempt."""

    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        WHATSAPP = "whatsapp", "WhatsApp"
        SMS = "sms", "SMS"
        IN_APP = "in_app", "In-App"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent / Handed Off"
        SIMULATED = "simulated", "Simulated (Dev / No API Credentials)"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    class NotificationType(models.TextChoices):
        CLASS_REMINDER = "class_reminder", "Next-Day Class Reminder"
        ADMISSION = "admission", "Admission Update"
        ASSESSMENT = "assessment", "Mock Test Update"
        SYSTEM = "system", "System Notification"

    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_logs",
    )
    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notification_logs",
    )
    class_session = models.ForeignKey(
        "academics.ClassSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reminder_logs",
    )
    notification_type = models.CharField(
        max_length=30,
        choices=NotificationType.choices,
        default=NotificationType.CLASS_REMINDER,
        db_index=True,
    )
    channel = models.CharField(max_length=20, choices=Channel.choices, db_index=True)
    sender_email = models.EmailField(blank=True)
    recipient_address = models.CharField(max_length=150)
    subject = models.CharField(max_length=200, blank=True)
    message_body = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    provider_name = models.CharField(max_length=80, blank=True)
    provider_message_id = models.CharField(max_length=120, blank=True)
    error_message = models.TextField(blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    dedup_key = models.CharField(
        max_length=160,
        unique=True,
        null=True,
        blank=True,
        help_text="Prevents duplicate reminders for the same student, class session, and channel.",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient_user", "channel", "is_read"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.get_channel_display()} -> {self.recipient_address} [{self.get_status_display()}]"
