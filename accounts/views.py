"""Portal-isolated authentication, registration, role routing, and password management."""
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core.models import AuditLog, Institution, SiteSetting
from core.permissions import STAFF_ROLES
from marketing.models import CommunicationConsent
from notifications.models import NotificationPreference
from students.models import StudentProfile

from .forms import AdminRegistrationForm, LoginForm, StudentRegistrationForm
from .models import User
from .portal_sessions import (
    PORTAL_ADMIN,
    PORTAL_FACULTY,
    PORTAL_STUDENT,
    VALID_PORTALS,
    login_to_portal,
    logout_portal,
)

logger = logging.getLogger(__name__)


def _client_ip(request) -> str:
    return (request.META.get("REMOTE_ADDR") or "unknown").strip()


def _redirect_for_user(user: User):
    if user.can_access_admin_dashboard:
        return redirect("dashboard:home")
    if user.is_faculty_member:
        return redirect("faculty:dashboard")
    if user.is_student_user:
        return redirect("students:dashboard")
    return redirect("core:home")


@login_required
def post_login_redirect(request):
    return _redirect_for_user(request.user)


def _portal_login(
    request,
    *,
    allowed_roles: set[str],
    portal_keys: set[str],
    template_name: str,
    portal_label: str,
    rejection_message: str,
    default_redirect_name,
    allowed_next_prefixes: tuple[str, ...],
    extra_context: dict | None = None,
):
    """Authenticate a user strictly within their designated portal while allowing parallel multi-portal sessions."""
    ctx_extra = extra_context or {}
    portal_users = getattr(request, "portal_users", {}) or {}
    next_url = request.POST.get("next") or request.GET.get("next") or ""

    if request.method == "GET":
        # Redirect only when the portal this login targets is already authenticated in parallel
        if portal_keys == {PORTAL_STUDENT} and PORTAL_STUDENT in portal_users:
            student_user = portal_users[PORTAL_STUDENT]
            target_route = default_redirect_name(student_user) if callable(default_redirect_name) else default_redirect_name
            return redirect(target_route)
        if next_url and next_url.startswith("/") and not next_url.startswith("//"):
            if next_url.startswith("/faculty/") and PORTAL_FACULTY in portal_users:
                return redirect(next_url)
            if (next_url.startswith("/dashboard/") or next_url.startswith("/django-admin/")) and PORTAL_ADMIN in portal_users:
                return redirect(next_url)

    ip = _client_ip(request)
    rate_key = f"login_attempts:{ip}"
    attempts = cache.get(rate_key, 0)

    if request.method == "POST":
        if attempts >= 15:
            messages.error(request, "Too many failed login attempts. Please wait a few minutes before trying again.")
            return render(request, template_name, {"form": LoginForm(request), "next": next_url, **ctx_extra}, status=429)

        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            if user.role not in allowed_roles:
                cache.set(rate_key, attempts + 1, timeout=300)
                AuditLog.record(
                    user,
                    "PORTAL_LOGIN_BLOCKED",
                    f"Blocked {user.email} ({user.role}) from signing in via {portal_label}.",
                    "User",
                    user.id,
                )
                form.add_error(None, rejection_message)
                return render(request, template_name, {"form": form, "next": next_url, **ctx_extra}, status=403)

            login_to_portal(request, user)
            cache.delete(rate_key)
            AuditLog.record(request, "USER_LOGIN", f"User {user.email} logged in via {portal_label}.", "User", user.id)
            prefixes = allowed_next_prefixes(user) if callable(allowed_next_prefixes) else allowed_next_prefixes
            if (
                next_url
                and next_url.startswith("/")
                and not next_url.startswith("//")
                and any(next_url.startswith(prefix) for prefix in prefixes)
            ):
                return redirect(next_url)
            target_route = default_redirect_name(user) if callable(default_redirect_name) else default_redirect_name
            return redirect(target_route)
        else:
            cache.set(rate_key, attempts + 1, timeout=300)
            logger.warning("Failed login attempt on %s from IP %s", portal_label, ip)
    else:
        form = LoginForm(request)

    return render(request, template_name, {"form": form, "next": next_url, **ctx_extra})


@require_http_methods(["GET", "POST"])
def login_view(request):
    """Student Login Portal — strictly rejects Admin/Staff and Faculty accounts."""
    return _portal_login(
        request,
        allowed_roles={User.Role.STUDENT},
        portal_keys={PORTAL_STUDENT},
        template_name="accounts/login.html",
        portal_label="Student Portal",
        rejection_message=(
            "Admin, staff, and faculty accounts cannot log in through the Student Portal. "
            "Please use the Admin & Faculty Login portal."
        ),
        default_redirect_name="students:dashboard",
        allowed_next_prefixes=("/student/", "/tests/", "/materials/", "/courses/"),
    )


def _is_institute_admin_registered() -> bool:
    """Return True once the institute / first non-demo administrator has registered."""
    return (
        Institution.objects.filter(admin_user__isnull=False)
        .exclude(admin_user__email__endswith="@ambition.demo")
        .exists()
        or User.objects.filter(role__in=[User.Role.ADMIN, User.Role.SUPER_ADMIN])
        .exclude(email__endswith="@ambition.demo")
        .exists()
    )


@require_http_methods(["GET", "POST"])
def admin_login_view(request):
    """Unified Admin, Staff & Faculty Login Portal — rejects Student accounts and routes each role to its allowed dashboard."""
    portal_users = getattr(request, "portal_users", {}) or {}
    return _portal_login(
        request,
        allowed_roles=set(STAFF_ROLES) | {User.Role.FACULTY},
        portal_keys={PORTAL_ADMIN, PORTAL_FACULTY},
        template_name="accounts/admin_login.html",
        portal_label="Admin & Faculty Portal",
        rejection_message=(
            "Student accounts cannot log in through the Admin & Faculty Portal. "
            "Please use the Student Login portal."
        ),
        default_redirect_name=lambda u: "dashboard:home" if u.can_access_admin_dashboard else "faculty:dashboard",
        allowed_next_prefixes=lambda u: ("/dashboard/", "/django-admin/") if u.can_access_admin_dashboard else ("/faculty/",),
        extra_context={
            "show_admin_register": not _is_institute_admin_registered(),
            "active_admin_user": portal_users.get(PORTAL_ADMIN),
            "active_faculty_user": portal_users.get(PORTAL_FACULTY),
        },
    )


@require_http_methods(["GET", "POST"])
def faculty_login_view(request):
    """Redirect legacy /accounts/faculty-login/ GETs to the unified Admin & Faculty Login; handle POST identically."""
    if request.method == "GET":
        next_param = request.GET.get("next") or ""
        target = redirect("accounts:admin_login")
        if next_param:
            from urllib.parse import quote
            return redirect(f"{target.url}?next={quote(next_param)}")
        return target
    return admin_login_view(request)


@require_http_methods(["POST"])
def logout_view(request):
    portal = (request.POST.get("portal") or "").strip()
    portal_users = getattr(request, "portal_users", {}) or {}
    target_user = portal_users.get(portal) if portal in VALID_PORTALS else (request.user if request.user.is_authenticated else None)
    if target_user is not None and getattr(target_user, "is_authenticated", False):
        AuditLog.record(request, "USER_LOGOUT", f"User {target_user.email} logged out.", "User", target_user.id)
    logout_portal(request, portal if portal in VALID_PORTALS else None)
    messages.info(request, "You have been logged out securely.")
    next_url = (request.POST.get("next") or "").strip()
    if next_url in {
        "/accounts/login/",
        "/accounts/faculty-login/",
        "/accounts/admin-login/",
        "/accounts/register/",
        "/accounts/admin-register/",
    }:
        return redirect(next_url)
    return redirect("core:home")


@require_http_methods(["GET", "POST"])
def register_view(request):
    portal_users = getattr(request, "portal_users", {}) or {}
    if PORTAL_STUDENT in portal_users:
        return redirect("students:dashboard")

    if request.method == "POST":
        form = StudentRegistrationForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = User.objects.create_user(
                    email=form.cleaned_data["email"],
                    password=form.cleaned_data["password"],
                    full_name=form.cleaned_data["full_name"],
                    mobile_number=form.cleaned_data["mobile_number"],
                    role=User.Role.STUDENT,
                )
                StudentProfile.objects.create(
                    user=user,
                    full_name=form.cleaned_data["full_name"],
                    mobile=form.cleaned_data["mobile_number"],
                    privacy_acknowledged_at=timezone.now(),
                )
                NotificationPreference.objects.create(
                    user=user,
                    whatsapp_number=form.cleaned_data["mobile_number"],
                )
                opt_in = form.cleaned_data.get("marketing_opt_in", False)
                existing_consent = (
                    CommunicationConsent.objects.filter(email__iexact=user.email).first()
                    or CommunicationConsent.objects.filter(mobile_number=form.cleaned_data["mobile_number"]).first()
                )
                if existing_consent and not existing_consent.user_id:
                    existing_consent.user = user
                    existing_consent.contact_name = form.cleaned_data["full_name"]
                    if not existing_consent.opted_out:
                        existing_consent.allow_email = opt_in
                        existing_consent.allow_whatsapp = opt_in
                        existing_consent.opted_out = not opt_in
                    existing_consent.save()
                else:
                    CommunicationConsent.objects.create(
                        user=user,
                        contact_name=form.cleaned_data["full_name"],
                        email=user.email,
                        mobile_number=form.cleaned_data["mobile_number"],
                        allow_email=opt_in,
                        allow_whatsapp=opt_in,
                        allow_sms=False,
                        opted_out=not opt_in,
                        consent_source="student_registration",
                    )
                AuditLog.record(user, "STUDENT_REGISTERED", f"New student registered: {user.email}", "User", user.id)

            login_to_portal(request, user)
            messages.success(request, "Welcome to AMBITION! Your student account has been created.")
            return redirect("students:dashboard")
    else:
        form = StudentRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def admin_register_view(request):
    """Register the initial AMBITION Administrator; closed permanently once institute is registered."""
    portal_users = getattr(request, "portal_users", {}) or {}
    if PORTAL_ADMIN in portal_users:
        return redirect("dashboard:home")

    if _is_institute_admin_registered():
        return render(
            request,
            "accounts/admin_register.html",
            {
                "form": AdminRegistrationForm(),
                "registration_closed": True,
            },
            status=403,
        )

    if request.method == "POST":
        form = AdminRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                if _is_institute_admin_registered():
                    return render(
                        request,
                        "accounts/admin_register.html",
                        {"form": AdminRegistrationForm(), "registration_closed": True},
                        status=403,
                    )
                admin_email = form.cleaned_data["email"]
                mobile = form.cleaned_data["mobile_number"]
                site = SiteSetting.get_solo()
                inst_name = site.institute_name or "AMBITION Government Job Academy"
                location = (form.cleaned_data.get("location_label") or "").strip() or site.location_label

                institution, _ = Institution.objects.update_or_create(
                    slug="ambition-academy",
                    defaults={
                        "name": inst_name,
                        "sender_email": admin_email,
                        "contact_phone": mobile,
                        "location_label": location,
                        "is_active": True,
                    },
                )
                user = User.objects.create_user(
                    email=admin_email,
                    password=form.cleaned_data["password"],
                    full_name=form.cleaned_data["full_name"],
                    mobile_number=mobile,
                    role=User.Role.ADMIN,
                    institution=institution,
                    is_staff=True,
                )
                institution.admin_user = user
                institution.save(update_fields=["admin_user", "updated_at"])

                site.contact_email = admin_email
                site.contact_phone = mobile
                site.location_label = location
                if form.cleaned_data.get("whatsapp_number"):
                    site.whatsapp_number = form.cleaned_data["whatsapp_number"].strip()
                if form.cleaned_data.get("about_summary"):
                    site.about_summary = form.cleaned_data["about_summary"].strip()
                if form.cleaned_data.get("logo"):
                    site.logo = form.cleaned_data["logo"]
                site.contact_verified = True
                site.show_demo_banner = False
                site.is_setup_completed = bool(site.has_logo and site.contact_email and site.contact_phone)
                site.save()

                AuditLog.record(
                    user,
                    "ADMIN_REGISTERED",
                    f"Registered AMBITION admin {admin_email} as sender email.",
                    "Institution",
                    institution.id,
                )

            login_to_portal(request, user)
            messages.success(
                request,
                f"AMBITION Admin account created. {user.email} is now set as the sender email for reminders, campaigns, and notifications.",
            )
            return redirect("dashboard:home")
    else:
        form = AdminRegistrationForm()

    return render(request, "accounts/admin_register.html", {"form": form})
