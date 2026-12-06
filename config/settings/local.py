"""Local development settings for AMBITION Government Job Academy."""
import os
import sys

from .base import *  # noqa: F403,F401

DEBUG = env_bool("DJANGO_DEBUG", True)  # noqa: F405
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["127.0.0.1", "localhost", "testserver"])  # noqa: F405

# Use standard staticfiles storage locally so tests & dev don't require collectstatic
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
}

CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", True)  # noqa: F405

if not os.getenv("EMAIL_BACKEND"):
    EMAIL_BACKEND = (
        "django.core.mail.backends.locmem.EmailBackend"
        if "test" in sys.argv
        else "django.core.mail.backends.console.EmailBackend"
    )
