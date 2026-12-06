# AMBITION — Environment Variables Reference

Configure these variables in `.env` (never commit `.env` to Git):

| Variable | Description | Default / Example |
|---|---|---|
| `DJANGO_ENV` | `local` or `production` | `local` |
| `DJANGO_DEBUG` | `True` locally, `False` in production | `False` |
| `DJANGO_SECRET_KEY` | Cryptographic secret key (required in production) | Random 50+ char string |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames | `127.0.0.1,localhost` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins | `https://academy.example.com` |
| `DATABASE_URL` | Full PostgreSQL URI (overrides `DB_*`) | `postgresql://user:pass@host:5432/ambition` |
| `DB_ENGINE` | `sqlite` or `postgresql` | `sqlite` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection parameters | `ambition_db`, `5432` |
| `CELERY_BROKER_URL` | Redis broker URL | `redis://127.0.0.1:6379/0` |
| `CELERY_RESULT_BACKEND` | Redis result backend | `redis://127.0.0.1:6379/1` |
| `CELERY_TASK_ALWAYS_EAGER` | Run tasks synchronously in local dev (`True`/`False`) | `False` in prod |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | SMTP email configuration | Console backend locally |
| `AMBITION_WHATSAPP_NUMBER` | Institute WhatsApp click-to-chat number | `9198XXXXXXXX` |
| `WHATSAPP_CLOUD_API_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_API_VERSION` | Meta WhatsApp Cloud API credentials (optional; simulation mode if blank) | Blank |
| `SMS_PROVIDER_API_KEY`, `SMS_PROVIDER_SENDER_ID`, `SMS_PROVIDER_ENDPOINT` | SMS Gateway credentials (optional; simulation mode if blank) | Blank |
