"""Public admission enquiry submission and WhatsApp click-to-chat draft builder."""
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.portal_sessions import PORTAL_STUDENT
from core.models import SiteSetting
from courses.models import Category, Course
from marketing.models import CommunicationConsent
from students.models import StudentProfile

from .forms import PublicEnquiryForm
from .models import Enquiry


def build_whatsapp_draft_url(enquiry: Enquiry, whatsapp_number: str) -> str:
    """Create a WhatsApp wa.me draft URL (opening WhatsApp does NOT send the message automatically)."""
    digits = "".join(ch for ch in (whatsapp_number or "") if ch.isdigit())
    if not digits:
        return ""
    if len(digits) == 10:
        digits = f"91{digits}"
    text = (
        f"Hello AMBITION Government Job Academy,\n"
        f"I submitted an admission enquiry.\n"
        f"Name: {enquiry.student_name}\n"
        f"Mobile: {enquiry.mobile_number}\n"
        f"Exam Interest: {enquiry.interested_exam}\n"
        f"Course: {enquiry.course_display}\n"
        f"Preferred Mode: {enquiry.get_learning_mode_display()}"
    )
    if enquiry.message:
        text += f"\nNote: {enquiry.message}"
    return f"https://wa.me/{digits}?text={quote(text)}"


def _logged_in_student_initial(request) -> tuple[dict, object | None]:
    """Return autofill initial data (name, mobile, email) when a student portal session is active."""
    portal_users = getattr(request, "portal_users", {}) or {}
    student_user = portal_users.get(PORTAL_STUDENT)
    if student_user is None and request.user.is_authenticated and getattr(request.user, "is_student_user", False):
        student_user = request.user
    if not student_user:
        return {}, None

    profile = StudentProfile.objects.filter(user=student_user).first()
    full_name = (
        (profile.full_name.strip() if profile and profile.full_name else "")
        or (student_user.full_name or "").strip()
        or (student_user.get_full_name() or "").strip()
    )
    mobile = (
        (profile.mobile.strip() if profile and profile.mobile else "")
        or (student_user.mobile_number or "").strip()
    )
    email = (student_user.email or "").strip()

    initial = {}
    if full_name:
        initial["student_name"] = full_name
    if mobile:
        initial["mobile_number"] = mobile
    if email:
        initial["email"] = email
    return initial, student_user


@require_http_methods(["GET", "POST"])
def admission_view(request):
    site = SiteSetting.get_solo()
    wa_number = site.whatsapp_number or getattr(settings, "AMBITION_WHATSAPP_NUMBER", "")
    student_initial, student_user = _logged_in_student_initial(request)
    initial = dict(student_initial)
    course_slug = request.GET.get("course")
    if course_slug:
        course = Course.objects.filter(slug=course_slug, is_published=True, is_active=True).first()
        if course:
            initial["preferred_course"] = course.id
            initial["interested_exam"] = course.category.name

    submitted_enquiry = None
    whatsapp_url = ""

    if request.method == "POST":
        form = PublicEnquiryForm(request.POST)
        if form.is_valid():
            enquiry = form.save(commit=False)
            enquiry.consent_at = timezone.now()
            if not enquiry.preferred_course:
                enquiry.preferred_course_text = "Not sure yet"
            enquiry.save()

            if form.cleaned_data.get("marketing_opt_in"):
                existing_consent = None
                if enquiry.email:
                    existing_consent = CommunicationConsent.objects.filter(email__iexact=enquiry.email).first()
                if not existing_consent:
                    existing_consent = CommunicationConsent.objects.filter(mobile_number=enquiry.mobile_number).first()
                if existing_consent:
                    existing_consent.enquiry = enquiry
                    existing_consent.contact_name = enquiry.student_name
                    if enquiry.email and not existing_consent.email:
                        existing_consent.email = enquiry.email
                    # Respect prior explicit opt-out rather than silently re-subscribing via public form
                    if not existing_consent.opted_out:
                        if enquiry.email:
                            existing_consent.allow_email = True
                        existing_consent.allow_whatsapp = True
                    existing_consent.save()
                else:
                    CommunicationConsent.objects.create(
                        enquiry=enquiry,
                        contact_name=enquiry.student_name,
                        email=enquiry.email,
                        mobile_number=enquiry.mobile_number,
                        allow_email=bool(enquiry.email),
                        allow_whatsapp=True,
                        allow_sms=False,
                        opted_out=False,
                        consent_source="admission_enquiry",
                    )

            submitted_enquiry = enquiry
            whatsapp_url = build_whatsapp_draft_url(enquiry, wa_number)
            messages.success(
                request,
                "Thank you! Your admission enquiry has been saved in our system. Our counselling desk will contact you.",
            )
            form = PublicEnquiryForm(initial=student_initial)
    else:
        form = PublicEnquiryForm(initial=initial)

    categories = Category.objects.filter(is_active=True)
    return render(
        request,
        "public/admission.html",
        {
            "form": form,
            "categories": categories,
            "submitted_enquiry": submitted_enquiry,
            "whatsapp_url": whatsapp_url,
            "wa_configured": bool(wa_number),
            "autofilled_student": student_user,
        },
    )
