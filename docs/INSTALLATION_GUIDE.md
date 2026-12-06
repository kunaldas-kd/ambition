# AMBITION — Installation Guide (Windows & Linux)

## 1. Prerequisites
- Python 3.12+ (developed and verified on Python 3.13 / 3.14)
- PostgreSQL 15+ (for production or PostgreSQL local testing; SQLite works out of the box for local dev)
- Redis 7+ (required when running asynchronous Celery workers and Celery Beat)

## 2. Windows Setup (PowerShell)
```powershell
cd D:\CODING\Ambition
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py seed_demo_data --with-demo-users
python manage.py createsuperuser
python manage.py runserver
```

## 3. Linux / macOS Setup
```bash
cd /path/to/Ambition
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo_data --with-demo-users
python manage.py createsuperuser
python manage.py runserver
```

## 4. Running Celery Worker & Celery Beat (Separate Terminals)
Set `CELERY_TASK_ALWAYS_EAGER=False` in `.env` when running Redis + Celery:
```bash
celery -A config worker --loglevel=info
celery -A config beat --loglevel=info
```
