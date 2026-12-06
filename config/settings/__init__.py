"""Select settings module based on DJANGO_ENV (defaults to local)."""
import os

env = os.getenv("DJANGO_ENV", "local").strip().lower()
if env == "production":
    from .production import *  # noqa: F403,F401
else:
    from .local import *  # noqa: F403,F401
