"""Management command to run automated next-day class reminders."""
from datetime import date

from django.core.management.base import BaseCommand

from notifications.services import send_next_day_reminders


class Command(BaseCommand):
    help = "Send next-day class reminders for scheduled sessions (Asia/Kolkata)."

    def add_arguments(self, parser):
        parser.add_argument("--date", type=str, help="Target class date in YYYY-MM-DD format (defaults to tomorrow).")
        parser.add_argument("--force", action="store_true", help="Run even if ReminderSetting.is_enabled is False.")

    def handle(self, *args, **options):
        target_date = date.fromisoformat(options["date"]) if options.get("date") else None
        summary = send_next_day_reminders(target_date=target_date, force=options.get("force", False))
        self.stdout.write(self.style.SUCCESS(f"Reminder summary: {summary}"))
