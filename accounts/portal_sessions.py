"""Parallel portal-scoped session management (Admin/Staff, Faculty, and Student simultaneously)."""
from urllib.parse import urlparse

from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY, get_user_model
from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.contrib.auth.models import update_last_login
from django.utils.crypto import constant_time_compare

from core.permissions import STAFF_ROLES

PORTAL_ADMIN = "admin"
PORTAL_FACULTY = "faculty"
PORTAL_STUDENT = "student"
VALID_PORTALS = {PORTAL_ADMIN, PORTAL_FACULTY, PORTAL_STUDENT}

PORTAL_AUTH_SESSION_KEY = "_portal_auth"
LAST_DJANGO_UID_KEY = "_portal_auth_last_django_uid"


def portal_for_role(role: str | None) -> str | None:
    if not role:
        return None
    if role in STAFF_ROLES:
        return PORTAL_ADMIN
    if role == "faculty":
        return PORTAL_FACULTY
    if role == "student":
        return PORTAL_STUDENT
    return None


def portal_for_path(path: str) -> str | None:
    if not path:
        return None
    if (
        path.startswith("/dashboard/")
        or path.startswith("/django-admin/")
        or path.startswith("/admin/")
        or path.startswith("/accounts/admin-login/")
        or path.startswith("/accounts/admin-register/")
    ):
        return PORTAL_ADMIN
    if (
        path.startswith("/faculty/dashboard/")
        or path.startswith("/faculty/batches/")
        or path.startswith("/faculty/resources/")
        or path.startswith("/accounts/faculty-login/")
    ):
        return PORTAL_FACULTY
    if (
        path.startswith("/student/")
        or path.startswith("/tests/")
        or path.startswith("/accounts/login/")
        or path.startswith("/accounts/register/")
    ):
        return PORTAL_STUDENT
    return None


def portal_for_request(request) -> str | None:
    explicit = (request.GET.get("portal") or request.POST.get("portal") or "").strip().lower()
    if explicit in VALID_PORTALS:
        return explicit
    by_path = portal_for_path(request.path)
    if by_path:
        return by_path
    referer = request.META.get("HTTP_REFERER") or ""
    if referer:
        ref_path = urlparse(referer).path
        by_ref = portal_for_path(ref_path)
        if by_ref:
            return by_ref
    return None


def _load_valid_portal_users(request) -> dict[str, object]:
    """Load and verify all active portal user slots stored in the session."""
    User = get_user_model()
    raw_slots = request.session.get(PORTAL_AUTH_SESSION_KEY)
    if not isinstance(raw_slots, dict):
        return {}

    loaded = {}
    cleaned_slots = {}
    dirty = False
    for portal, entry in raw_slots.items():
        if portal not in VALID_PORTALS or not isinstance(entry, dict):
            dirty = True
            continue
        uid = entry.get("uid")
        stored_hash = entry.get("hash") or ""
        if not uid:
            dirty = True
            continue
        user = User.objects.filter(pk=uid, is_active=True).first()
        if not user:
            dirty = True
            continue
        if portal_for_role(user.role) != portal and not user.is_superuser:
            dirty = True
            continue
        if not constant_time_compare(user.get_session_auth_hash(), stored_hash):
            dirty = True
            continue
        loaded[portal] = user
        cleaned_slots[portal] = entry

    if dirty:
        if cleaned_slots:
            request.session[PORTAL_AUTH_SESSION_KEY] = cleaned_slots
        else:
            request.session.pop(PORTAL_AUTH_SESSION_KEY, None)
    return loaded


def login_to_portal(request, user) -> str:
    """
    Authenticate `user` into their role's dedicated portal slot without overwriting
    other portals' sessions in the same browser.
    """
    portal = portal_for_role(user.role) or PORTAL_STUDENT
    existing_slots = request.session.get(PORTAL_AUTH_SESSION_KEY)

    if not request.session.session_key or not isinstance(existing_slots, dict) or not existing_slots:
        django_login(request, user)
        slots = {}
    else:
        backend = getattr(user, "backend", "django.contrib.auth.backends.ModelBackend")
        request.session[SESSION_KEY] = str(user.pk)
        request.session[BACKEND_SESSION_KEY] = backend
        request.session[HASH_SESSION_KEY] = user.get_session_auth_hash()
        update_last_login(None, user)
        slots = dict(existing_slots)

    slots[portal] = {
        "uid": user.pk,
        "hash": user.get_session_auth_hash(),
    }
    request.session[PORTAL_AUTH_SESSION_KEY] = slots
    request.session[LAST_DJANGO_UID_KEY] = str(request.session.get(SESSION_KEY) or "")
    request.session.set_expiry(0)  # Ensure browser close clears the session cookie automatically
    request.session.modified = True
    request.user = user
    if not hasattr(request, "portal_users") or not isinstance(request.portal_users, dict):
        request.portal_users = {}
    request.portal_users[portal] = user
    request.active_portal = portal
    return portal


def logout_portal(request, portal: str | None = None):
    """
    Log out only the specified portal (`admin`, `faculty`, or `student`) while keeping
    other parallel portals active, or log out all portals when `portal` is omitted.
    """
    if not portal or portal not in VALID_PORTALS:
        request.session.pop(PORTAL_AUTH_SESSION_KEY, None)
        request.session.pop(LAST_DJANGO_UID_KEY, None)
        django_logout(request)
        request.portal_users = {}
        request.active_portal = None
        return

    slots = dict(request.session.get(PORTAL_AUTH_SESSION_KEY) or {})
    slots.pop(portal, None)
    if not slots:
        request.session.pop(PORTAL_AUTH_SESSION_KEY, None)
        request.session.pop(LAST_DJANGO_UID_KEY, None)
        django_logout(request)
        request.portal_users = {}
        request.active_portal = None
        return

    request.session[PORTAL_AUTH_SESSION_KEY] = slots
    # Keep Django's fallback _auth_user_id aligned to one of the remaining active portal users
    portal_users = _load_valid_portal_users(request)
    if not portal_users:
        request.session.pop(PORTAL_AUTH_SESSION_KEY, None)
        request.session.pop(LAST_DJANGO_UID_KEY, None)
        django_logout(request)
        request.portal_users = {}
        request.active_portal = None
        return

    fallback_portal, fallback_user = next(iter(portal_users.items()))
    request.session[SESSION_KEY] = str(fallback_user.pk)
    request.session[HASH_SESSION_KEY] = fallback_user.get_session_auth_hash()
    request.session[LAST_DJANGO_UID_KEY] = str(fallback_user.pk)
    request.session.modified = True
    request.portal_users = portal_users
    request.active_portal = fallback_portal


class PortalSessionMiddleware:
    """Resolve `request.user` per portal path so Admin/Staff, Faculty, and Student stay logged in simultaneously."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        django_uid = str(request.session.get(SESSION_KEY) or "")
        last_portal_uid = str(request.session.get(LAST_DJANGO_UID_KEY) or "")

        # If Django auth was changed externally (e.g. test client.force_login), sync cleanly
        if django_uid != last_portal_uid:
            request.session.pop(PORTAL_AUTH_SESSION_KEY, None)
            request.session.pop(LAST_DJANGO_UID_KEY, None)

        portal_users = _load_valid_portal_users(request)
        if not portal_users and getattr(request, "user", None) and request.user.is_authenticated:
            inferred = portal_for_role(getattr(request.user, "role", None))
            if inferred:
                portal_users = {inferred: request.user}

        request.portal_users = portal_users
        target_portal = portal_for_request(request)

        if target_portal and target_portal in portal_users:
            request.user = portal_users[target_portal]
            request.active_portal = target_portal
        elif target_portal is None and portal_users:
            # Public/shared routes prefer student -> faculty -> admin if active
            for cand in (PORTAL_STUDENT, PORTAL_FACULTY, PORTAL_ADMIN):
                if cand in portal_users:
                    request.user = portal_users[cand]
                    request.active_portal = cand
                    break
        else:
            request.active_portal = portal_for_role(getattr(request.user, "role", None)) if getattr(request.user, "is_authenticated", False) else None

        return self.get_response(request)
