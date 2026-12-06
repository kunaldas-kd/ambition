# AMBITION Development Progress

## Completed
- Modular Django 6.1 architecture with 15 domain apps and split `config/settings/` (`base.py`, `local.py`, `production.py`), PostgreSQL + SQLite dev fallback, WhiteNoise, Gunicorn, Celery + Redis (`Asia/Kolkata`).
- Custom `accounts.User` model (6 roles) created before initial database migration, with backend RBAC enforcement (`core/permissions.py`).
- All public pages, digital course-wise syllabus system (`Course -> Subject -> Chapter -> Topic`), admission enquiry + WhatsApp draft hand-off, study materials, exam updates, current affairs, and verified results/faculty views.
- Student Portal, Faculty Portal, Timed Online Mock Test Engine, and 20-module Custom Admin Console (`/dashboard/`).
- Automated Next-Day Class Reminders (Celery Beat, `ReminderSetting`, `dedup_key`, provider abstraction with simulation mode) and Marketing Automation (10 campaign types, 7 segments, `CommunicationConsent`, opt-out routes).
- Deployment files (`Dockerfile`, `docker-compose.yml`, `render.yaml`, `build.sh`, `.env.example`) and 12 documentation files (`README.md` + 11 in `docs/`).
- Automated test suite: 19/19 tests passing.
