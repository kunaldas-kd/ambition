# AMBITION Government Job Academy

> **Tagline:** Your Dream. Our Guidance.  
> **Domain:** Government Competitive Examination Coaching Institute (All Government Exams)  
> **Tech Stack:** Python, Django 6.1, PostgreSQL / SQLite, Celery, Redis, WhiteNoise, Gunicorn, HTML5, CSS3, Bootstrap 5, JavaScript

---

## Key Capabilities

1. **Public Website (17 Views)**: Home, About, Courses (with search & category/mode filters), Course Details, Digital Syllabus Directory, Study Materials, Exam Updates (with official source links), Current Affairs, Online Test Series, Admission Enquiry (DB + WhatsApp draft hand-off), Faculty, Verified Results, Contact, FAQ, Privacy Policy, Terms & Conditions, Disclaimer, and Custom 404/403 pages.
2. **Role-Based Access Control (6 Roles)**: Super Admin / Owner, Administrator, Content Manager, Teacher / Faculty, Marketing Manager, and Student — strictly enforced in backend views.
3. **Digital Course-Wise Syllabus Management**: Hierarchical `Course -> Subject -> Chapter -> Topic` builder with version lifecycle (`Draft`, `Published`, `Archived`), downloadable PDFs, last-updated tracking, and coverage reports.
4. **Student Portal & Timed Mock Test Engine**: Enrolled courses, batch timetable, next-day reminder history, downloadable materials, server-timed MCQ tests with negative marking, mark-for-review, auto-submission on expiry, duplicate-submission prevention, and subject-wise analytics.
5. **Automated Next-Day Class Reminders (Asia/Kolkata)**: Celery Beat + configurable `ReminderSetting` (enable/disable, IST send time, In-App/Email/WhatsApp/SMS channels), provider abstraction with honest simulation fallback when API keys are absent, duplicate prevention (`dedup_key`), delivery logs, and retry support.
6. **Automated Marketing & Promotional Campaigns**: 10 campaign types, 7 audience segments, strict `CommunicationConsent` & opt-out enforcement (`/marketing/opt-out/<token>/`), test sends, simulation mode, click tracking, and campaign analytics.
7. **Custom Admin Console (20 Modules)**: Full sidebar operations console under `/dashboard/` alongside Django Admin (`/django-admin/`).

---

## Quick Start (Local Windows / Linux)

```powershell
# 1. Activate virtual environment
.\.venv\Scripts\Activate.ps1   # Windows PowerShell
# source .venv/bin/activate     # Linux / macOS

# 2. Copy environment template
Copy-Item .env.example .env

# 3. Apply database migrations
python manage.py migrate

# 4. Seed sample categories, courses, syllabi, notices, mock test & demo users
python manage.py seed_demo_data --with-demo-users

# 5. Create your own Super Admin securely
python manage.py createsuperuser

# 6. Start the development server
python manage.py runserver
```

### Demo Accounts (created only when `--with-demo-users` is passed)
- **Super Admin:** `owner@ambition.demo` / `AmbitionDemo@2026`
- **Admin:** `admin@ambition.demo` / `AmbitionDemo@2026`
- **Content Manager:** `content@ambition.demo` / `AmbitionDemo@2026`
- **Marketing Manager:** `marketing@ambition.demo` / `AmbitionDemo@2026`
- **Faculty:** `faculty@ambition.demo` / `AmbitionDemo@2026`
- **Student:** `student@ambition.demo` / `AmbitionDemo@2026`

---

## Documentation Index (`docs/`)

- [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md)
- [INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md)
- [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md)
- [USER_ROLES_AND_PERMISSIONS.md](docs/USER_ROLES_AND_PERMISSIONS.md)
- [ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md)
- [STUDENT_GUIDE.md](docs/STUDENT_GUIDE.md)
- [CLASS_REMINDER_GUIDE.md](docs/CLASS_REMINDER_GUIDE.md)
- [MARKETING_AUTOMATION_GUIDE.md](docs/MARKETING_AUTOMATION_GUIDE.md)
- [TEST_REPORT.md](docs/TEST_REPORT.md)
- [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
- [ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md)
