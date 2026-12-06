# AMBITION — Automated Next-Day Class Reminder Guide

## How It Works
1. **Timetable Input**: Admin or assigned Faculty schedules `ClassSession` records (`scheduled` or `rescheduled`) in `Asia/Kolkata` timezone.
2. **Celery Beat Check**: Every 15 minutes (`dispatch_due_next_day_reminders` in `notifications/tasks.py`), Celery checks `ReminderSetting`:
   - Is `is_enabled == True`?
   - Has current IST time reached `send_time`?
   - Has today's run (`last_run_date`) not executed yet?
3. **Recipient Matching**: Finds all `Enrolment` records with `status='active'` in each session's `Batch` where both `StudentProfile` and `User` are active.
4. **Preference & Duplicate Protection**:
   - Checks `NotificationPreference` per user per channel.
   - Uses a database-enforced unique `dedup_key = "reminder:<student_id>:<session_id>:<channel>"` so duplicate reminders are never sent for the same student, session, and channel.
5. **Provider Abstraction & Honest Logging**:
   - `InAppProvider` writes directly to the Student Portal notification center (`sent`).
   - `EmailProvider` uses configured SMTP (`sent`) or local console/locmem backend.
   - `WhatsAppCloudProvider` & `SMSProvider` send via API when configured, or record `simulated` with a clear notice when credentials are missing.
6. **Manual Trigger & Retries**:
   - Run from Admin Console (`/dashboard/reminders/`) via **Trigger Next-Day Reminders Now** or CLI: `python manage.py send_next_day_reminders --force`.
   - Eligible `failed` logs can be retried individually from the Reminder Logs table.
