# AMBITION — Project Architecture

## 1. Architectural Overview
AMBITION Government Job Academy is built as a modular monolithic Django 6.1 application backed by PostgreSQL (with SQLite supported for local development), Redis, and Celery/Celery Beat.

```text
Browser / Mobile
   │
   ▼
Gunicorn + WhiteNoise (Static Files)
   │
   ▼
Django URL Router (config/urls.py)
   ├── Public Website (core, courses, admissions, materials, notices, results, faculty, assessments)
   ├── Student Portal (/student/...)
   ├── Faculty Portal (/faculty/dashboard/...)
   └── Custom Admin Console (/dashboard/...) + Django Admin (/django-admin/)
   │
   ├──► PostgreSQL / SQLite (Django ORM)
   └──► Redis Broker ──► Celery Worker & Celery Beat (Asia/Kolkata)
                             ├── Next-Day Class Reminders
                             └── Scheduled Marketing Campaigns
```

## 2. Django Applications
- `core`: `SiteSetting`, `FAQ`, `Testimonial`, `AuditLog`, public pages, custom 404/403, role decorators, `core/dashboard/` admin console, management commands.
- `accounts`: Custom `User` (`AUTH_USER_MODEL = "accounts.User"`), authentication, registration, password reset.
- `courses`: `Category`, `Course`, `Subject`, `SyllabusVersion`, `SyllabusChapter`, `SyllabusTopic`.
- `students`: `StudentProfile`, `Enrolment`, student dashboard & self-service portal.
- `faculty`: `FacultyProfile`, public verified directory, faculty batch & resource portal.
- `academics`: `Batch`, `ClassSession` timetable.
- `admissions`: `Enquiry`, server-side validation, WhatsApp draft hand-off, lead conversion.
- `materials`: `Material` upload validation and permission-checked downloads.
- `notices`: `Notice` (official exam updates) and `CurrentAffairsArticle`.
- `assessments`: `MockTest`, `Question`, `TestAttempt`, `Answer` timed evaluation engine.
- `results`: `PublishedResult` (verified & consented public showcase).
- `notifications`: `ReminderSetting`, `NotificationPreference`, `NotificationTemplate`, `NotificationLog`, provider abstraction, Celery tasks.
- `marketing`: `CommunicationConsent`, `MarketingCampaign`, `CampaignRecipient`, opt-out routes, Celery tasks.
- `payments`: `PaymentRecord`, printable receipts, manual/offline fee ledger.
- `reports`: Reporting structure integrated with `/dashboard/reports/`.
