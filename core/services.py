"""Shared domain services for AMBITION (institution sender resolution)."""
from django.conf import settings


def resolve_institution_sender(institution=None, course=None, user=None):
    """
    Resolve (institution_obj, sender_email, formatted_from_email) for a specific institution.

    Priority:
    1. Explicit institution
    2. Course's institution
    3. User's administered_institution or institution
    4. Most recently registered active Institution
    5. SiteSetting.contact_email / latest active Admin user's email
    6. settings.DEFAULT_FROM_EMAIL
    """
    from accounts.models import User
    from core.models import Institution, SiteSetting

    inst = institution
    if not inst and course is not None:
        inst = getattr(course, "institution", None)
    if not inst and user is not None:
        inst = getattr(user, "administered_institution", None) or getattr(user, "institution", None)
    if not inst:
        inst = Institution.objects.filter(is_active=True).exclude(sender_email="").order_by("-created_at").first()

    if inst and inst.sender_email:
        return inst, inst.sender_email, inst.get_from_email()

    if user is not None and getattr(user, "email", "") and getattr(user, "is_admin_staff", False):
        site = SiteSetting.get_solo()
        return None, user.email, f"{site.institute_name} <{user.email}>"

    site = SiteSetting.get_solo()
    if site.contact_email and "@" in site.contact_email:
        return None, site.contact_email, f"{site.institute_name} <{site.contact_email}>"

    latest_admin = (
        User.objects.filter(role__in=[User.Role.ADMIN, User.Role.SUPER_ADMIN], is_active=True)
        .exclude(email="")
        .order_by("-date_joined")
        .first()
    )
    if latest_admin:
        return None, latest_admin.email, f"{site.institute_name} <{latest_admin.email}>"

    default_from = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@ambitionacademy.example")
    return None, default_from, default_from
