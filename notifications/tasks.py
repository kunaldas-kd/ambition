"""Celery tasks for automated next-day class reminders."""
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import ReminderSetting
from .services import send_next_day_reminders


@shared_task(name="notifications.tasks.dispatch_due_next_day_reminders")
def dispatch_due_next_day_reminders():
    """
    Periodic Celery Beat task (Asia/Kolkata): checks if reminders are enabled,
    current local IST time has reached ReminderSetting.send_time, and today hasn't run yet.
    """
    settings_obj = ReminderSetting.get_solo()
    if not settings_obj.is_enabled:
        return {"skipped": "disabled"}

    now_local = timezone.localtime()
    today_local = now_local.date()
    if settings_obj.last_run_date == today_local:
        return {"skipped": "already_ran_today"}

    if now_local.time() < settings_obj.send_time:
        return {"skipped": "before_configured_send_time"}

    tomorrow = today_local + timedelta(days=1)
    return send_next_day_reminders(target_date=tomorrow)


@shared_task(name="notifications.tasks.run_next_day_reminders_now")
def run_next_day_reminders_now(target_date_iso: str | None = None, force: bool = True):
    """Explicit task to run next-day reminders immediately from admin dashboard or CLI."""
    from datetime import date

    target_date = date.fromisoformat(target_date_iso) if target_date_iso else None
    return send_next_day_reminders(target_date=target_date, force=force)
