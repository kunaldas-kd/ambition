"""Service layer for next-day class reminder scheduling, duplicate prevention, and retries."""
from datetime import date, timedelta
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from academics.models import ClassSession
from core.services import resolve_institution_sender
from students.models import Enrolment

from .models import (
    DEFAULT_CLASS_REMINDER_BODY,
    NotificationLog,
    NotificationPreference,
    NotificationTemplate,
    ReminderSetting,
)
from .providers import get_provider

logger = logging.getLogger(__name__)


def build_reminder_context(student, session: ClassSession) -> dict[str, str]:
    """Build template context dictionary for a student and class session."""
    return {
        "student_name": student.full_name,
        "course_name": session.batch.course.title,
        "batch_name": session.batch.name,
        "subject_name": session.subject_display,
        "topic": session.topic,
        "class_date": session.session_date.strftime("%d %b %Y (%A)"),
        "class_time": session.time_range_display,
        "mode": session.get_mode_display(),
        "location": session.location_or_meeting or session.batch.classroom_or_link or "See student portal",
    }


def render_reminder_message(channel: str, context: dict[str, str]) -> tuple[str, str]:
    """Render subject and body from configured active NotificationTemplate or default."""
    template = NotificationTemplate.objects.filter(
        code="next_day_class_reminder",
        channel=channel,
        is_active=True,
    ).first()
    if not template:
        template = NotificationTemplate.objects.filter(
            channel=channel,
            is_active=True,
        ).first()
    subject_tpl = (
        template.subject_template
        if template and template.subject_template
        else "AMBITION Class Reminder: {subject_name} Tomorrow ({class_date})"
    )
    body_tpl = template.body_template if template and template.body_template else DEFAULT_CLASS_REMINDER_BODY

    class _SafeDict(dict):
        def __missing__(self, key):
            return f"{{{key}}}"

    safe_ctx = _SafeDict(context)
    try:
        rendered_subject = subject_tpl.format_map(safe_ctx)
    except ValueError:
        rendered_subject = subject_tpl
    try:
        rendered_body = body_tpl.format_map(safe_ctx)
    except ValueError:
        rendered_body = body_tpl
    return rendered_subject, rendered_body


def _recipient_for_channel(student, pref: NotificationPreference, channel: str) -> str:
    if channel == NotificationLog.Channel.EMAIL:
        return (student.user.email or "").strip()
    if channel == NotificationLog.Channel.WHATSAPP:
        return (pref.whatsapp_number or student.mobile or student.user.mobile_number or "").strip()
    if channel == NotificationLog.Channel.SMS:
        return (student.mobile or student.user.mobile_number or "").strip()
    if channel == NotificationLog.Channel.IN_APP:
        return f"user:{student.user_id}"
    return ""


def _student_allows_channel(pref: NotificationPreference, channel: str) -> bool:
    return {
        NotificationLog.Channel.EMAIL: pref.class_reminder_email,
        NotificationLog.Channel.WHATSAPP: pref.class_reminder_whatsapp,
        NotificationLog.Channel.SMS: pref.class_reminder_sms,
        NotificationLog.Channel.IN_APP: pref.class_reminder_in_app,
    }.get(channel, False)


def send_next_day_reminders(target_date: date | None = None, force: bool = False) -> dict[str, int]:
    """
    Identify all scheduled/rescheduled classes for target_date (defaults to tomorrow in Asia/Kolkata),
    match actively enrolled students, verify preferences and deduplication, and dispatch reminders.
    """
    settings_obj = ReminderSetting.get_solo()
    summary = {
        "sessions": 0,
        "sent": 0,
        "simulated": 0,
        "failed": 0,
        "skipped_duplicate": 0,
        "skipped_preference": 0,
    }
    if not settings_obj.is_enabled and not force:
        return summary

    if target_date is None:
        target_date = timezone.localdate() + timedelta(days=1)

    active_channels = []
    if settings_obj.send_in_app:
        active_channels.append(NotificationLog.Channel.IN_APP)
    if settings_obj.send_email:
        active_channels.append(NotificationLog.Channel.EMAIL)
    if settings_obj.send_whatsapp:
        active_channels.append(NotificationLog.Channel.WHATSAPP)
    if settings_obj.send_sms:
        active_channels.append(NotificationLog.Channel.SMS)

    sessions = (
        ClassSession.objects.select_related("batch", "batch__course", "subject")
        .filter(
            session_date=target_date,
            status__in=[ClassSession.Status.SCHEDULED, ClassSession.Status.RESCHEDULED],
            batch__is_active=True,
            batch__is_archived=False,
        )
        .order_by("start_time")
    )
    summary["sessions"] = sessions.count()

    for session in sessions:
        inst, sender_email, from_email = resolve_institution_sender(course=session.batch.course)
        enrolments = (
            Enrolment.objects.select_related("student", "student__user")
            .filter(
                batch=session.batch,
                status=Enrolment.Status.ACTIVE,
                student__is_active=True,
                student__user__is_active=True,
            )
        )
        for enrolment in enrolments:
            student = enrolment.student
            pref = NotificationPreference.for_user(student.user)
            context = build_reminder_context(student, session)

            for channel in active_channels:
                if not _student_allows_channel(pref, channel):
                    summary["skipped_preference"] += 1
                    continue

                dedup_key = (
                    f"reminder:{student.id}:{session.id}:"
                    f"{session.session_date.isoformat()}:{session.start_time.strftime('%H%M')}:{channel}"
                )
                if NotificationLog.objects.filter(dedup_key=dedup_key).exists():
                    summary["skipped_duplicate"] += 1
                    continue

                recipient_addr = _recipient_for_channel(student, pref, channel)
                subject, body = render_reminder_message(channel, context)

                if not recipient_addr:
                    try:
                        with transaction.atomic():
                            NotificationLog.objects.create(
                                recipient_user=student.user,
                                student=student,
                                class_session=session,
                                notification_type=NotificationLog.NotificationType.CLASS_REMINDER,
                                channel=channel,
                                sender_email=sender_email,
                                recipient_address="",
                                subject=subject,
                                message_body=body,
                                status=NotificationLog.Status.FAILED,
                                provider_name=channel,
                                error_message="Missing valid contact detail for selected channel.",
                                dedup_key=dedup_key,
                            )
                            summary["failed"] += 1
                    except IntegrityError:
                        summary["skipped_duplicate"] += 1
                    continue

                try:
                    with transaction.atomic():
                        log = NotificationLog.objects.create(
                            recipient_user=student.user,
                            student=student,
                            class_session=session,
                            notification_type=NotificationLog.NotificationType.CLASS_REMINDER,
                            channel=channel,
                            sender_email=sender_email,
                            recipient_address=recipient_addr,
                            subject=subject,
                            message_body=body,
                            status=NotificationLog.Status.PENDING,
                            dedup_key=dedup_key,
                        )
                except IntegrityError:
                    summary["skipped_duplicate"] += 1
                    continue

                provider = get_provider(channel)
                result = provider.send(
                    recipient_addr,
                    subject,
                    body,
                    from_email=from_email,
                    reply_to=[sender_email] if "@" in sender_email else None,
                )
                log.status = result.status
                log.provider_name = result.provider_name
                log.provider_message_id = result.provider_message_id
                log.error_message = result.error_message
                if result.status in {NotificationLog.Status.SENT, NotificationLog.Status.SIMULATED}:
                    log.sent_at = timezone.now()
                log.save()

                if result.status == NotificationLog.Status.SENT:
                    summary["sent"] += 1
                elif result.status == NotificationLog.Status.SIMULATED:
                    summary["simulated"] += 1
                else:
                    summary["failed"] += 1

    if not force or target_date == timezone.localdate() + timedelta(days=1):
        settings_obj.last_run_date = timezone.localdate()
        settings_obj.save(update_fields=["last_run_date", "updated_at"])
    logger.info("Next-day reminder run for %s completed: %s", target_date, summary)
    return summary


def retry_failed_notification(log: NotificationLog) -> NotificationLog:
    """Retry a failed NotificationLog entry using its configured provider."""
    if log.status != NotificationLog.Status.FAILED:
        return log
    if not log.recipient_address:
        log.error_message = "Cannot retry: missing recipient contact address."
        log.save(update_fields=["error_message", "updated_at"])
        return log

    provider = get_provider(log.channel)
    course = log.class_session.batch.course if log.class_session else None
    _, sender_email, from_email = resolve_institution_sender(course=course)
    if log.sender_email:
        sender_email = log.sender_email
    else:
        log.sender_email = sender_email
    result = provider.send(
        log.recipient_address,
        log.subject,
        log.message_body,
        from_email=from_email,
        reply_to=[sender_email] if "@" in sender_email else None,
    )
    log.status = result.status
    log.provider_name = result.provider_name
    log.provider_message_id = result.provider_message_id
    log.error_message = result.error_message
    if result.status in {NotificationLog.Status.SENT, NotificationLog.Status.SIMULATED}:
        log.sent_at = timezone.now()
    log.save()
    return log
