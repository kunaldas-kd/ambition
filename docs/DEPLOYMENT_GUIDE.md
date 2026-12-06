# AMBITION — Production Deployment Guide

> **Note:** GitHub Pages hosts static files only and **cannot** run Django, PostgreSQL, Celery, or Redis. Deploy AMBITION on a Django-compatible host (Docker Compose, Render, Railway, or a Linux VPS with Nginx/Gunicorn/Supervisor).

## 1. Pre-Deployment Checklist
- Set `DJANGO_ENV=production` and `DJANGO_DEBUG=False`.
- Set a strong random `DJANGO_SECRET_KEY`.
- Configure `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS`.
- Configure PostgreSQL (`DATABASE_URL` or `DB_ENGINE=postgresql` + `DB_*`).
- Configure Redis (`CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`) and set `CELERY_TASK_ALWAYS_EAGER=False`.
- Replace all demo `SiteSetting`, sample faculty, sample results, and sample notices with real verified institute data.

## 2. Docker Compose Deployment
```bash
cp .env.example .env
# Edit .env with production secrets & PostgreSQL/Redis credentials
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

## 3. Render Deployment
Use the included `render.yaml` Blueprint and `build.sh` to provision:
- Web Service (`gunicorn config.wsgi:application`)
- PostgreSQL Database
- Redis Service
- Celery Worker & Celery Beat Background Workers

## 4. Database Backup & Restore (PostgreSQL)
```bash
# Backup
pg_dump -U ambition_user -h localhost -d ambition_db -F c -f ambition_backup.dump

# Restore
pg_restore -U ambition_user -h localhost -d ambition_db --clean --if-exists ambition_backup.dump
```
