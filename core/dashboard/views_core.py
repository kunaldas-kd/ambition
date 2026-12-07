"""Core Admin Dashboard overview, reports, settings, FAQs, testimonials, and user role views."""
import csv
import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from academics.models import Batch, ClassSession
from accounts.models import User
from admissions.models import Enquiry
from assessments.models import MockTest, TestAttempt
from core.models import AuditLog, FAQ, Institution, SiteSetting, Testimonial
from core.permissions import STAFF_ROLES, role_required
from core.validators import parse_int_id, sanitize_csv_cell
from courses.models import Course, SyllabusVersion
from marketing.models import MarketingCampaign
from materials.models import Material
from notices.models import Notice
from notifications.models import NotificationLog
from payments.models import PaymentRecord
from payments.razorpay_service import get_razorpay_config, test_razorpay_connection
from students.models import Enrolment, StudentProfile

from .forms import (
    FAQForm,
    SiteBrandingForm,
    SiteContactForm,
    SiteFeeSettingsForm,
    SiteHomepageContentForm,
    SitePaymentSwitchesForm,
    SiteRazorpayForm,
    SiteSettingForm,
    SiteSocialLinksForm,
    TestimonialForm,
)

CONTENT_ROLES = {User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.CONTENT_MANAGER}
OPS_ROLES = {User.Role.SUPER_ADMIN, User.Role.ADMIN}
MARKETING_ROLES = {User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.MARKETING_MANAGER}


@role_required(*STAFF_ROLES)
def dashboard_home_view(request):
    today = timezone.localdate()
    is_ops = request.user.is_admin_staff
    q = (request.GET.get("q") or "").strip()

    search_results = {}
    if q:
        search_results["courses"] = Course.objects.filter(Q(title__icontains=q) | Q(code__icontains=q))[:5]
        if is_ops:
            search_results["students"] = StudentProfile.objects.filter(
                Q(full_name__icontains=q) | Q(student_code__icontains=q) | Q(mobile__icontains=q)
            )[:5]
            search_results["enquiries"] = Enquiry.objects.filter(
                Q(student_name__icontains=q) | Q(mobile_number__icontains=q) | Q(interested_exam__icontains=q)
            )[:5]

    enquiry_stats = list(Enquiry.objects.values("status").annotate(count=Count("id")).order_by("status"))
    home_chart = {
        "labels": [row["status"].title() for row in enquiry_stats],
        "counts": [row["count"] for row in enquiry_stats],
    }

    total_collected = (
        PaymentRecord.objects.filter(
            status__in=[PaymentRecord.Status.PAID, PaymentRecord.Status.PARTIAL]
        ).aggregate(total=Sum("amount_paid"))["total"]
        if is_ops
        else None
    )
    razorpay_total = (
        PaymentRecord.objects.filter(
            status__in=[PaymentRecord.Status.PAID, PaymentRecord.Status.PARTIAL],
            payment_method=PaymentRecord.Method.RAZORPAY,
        ).aggregate(total=Sum("amount_paid"))["total"]
        if is_ops
        else None
    )
    recent_razorpay_payments = (
        PaymentRecord.objects.filter(
            payment_method=PaymentRecord.Method.RAZORPAY,
            status=PaymentRecord.Status.PAID,
        )
        .select_related("student", "course")
        .order_by("-created_at")[:5]
        if is_ops
        else PaymentRecord.objects.none()
    )
    razorpay_cfg = get_razorpay_config() if is_ops else {}
    reminders_today = (
        NotificationLog.objects.filter(
            notification_type=NotificationLog.NotificationType.CLASS_REMINDER,
            created_at__date=today,
        ).count()
        if is_ops
        else 0
    )

    context = {
        "is_ops": is_ops,
        "q": q,
        "search_results": search_results,
        "total_students": StudentProfile.objects.filter(is_active=True).count(),
        "active_courses": Course.objects.filter(is_active=True, is_published=True).count(),
        "active_batches": Batch.objects.filter(is_active=True, is_archived=False).count(),
        "new_enquiries": Enquiry.objects.filter(status=Enquiry.Status.NEW).count(),
        "total_enquiries": Enquiry.objects.count(),
        "upcoming_classes_count": ClassSession.objects.filter(
            session_date__gte=today,
            status__in=[ClassSession.Status.SCHEDULED, ClassSession.Status.RESCHEDULED],
        ).count(),
        "published_syllabi": SyllabusVersion.objects.filter(status=SyllabusVersion.Status.PUBLISHED).count(),
        "active_notices": Notice.objects.filter(is_published=True, status=Notice.Status.ACTIVE).count(),
        "total_collected": total_collected,
        "razorpay_total": razorpay_total,
        "recent_razorpay_payments": recent_razorpay_payments,
        "razorpay_cfg": razorpay_cfg,
        "campaigns_count": MarketingCampaign.objects.count(),
        "reminders_today": reminders_today,
        "recent_enquiries": Enquiry.objects.select_related("preferred_course")[:5] if is_ops else Enquiry.objects.none(),
        "upcoming_classes": ClassSession.objects.select_related("batch", "subject")
        .filter(session_date__gte=today)
        .order_by("session_date", "start_time")[:5],
        "recent_logs": AuditLog.objects.select_related("actor")[:8] if is_ops else AuditLog.objects.none(),
        "home_chart_data": home_chart,
    }
    return render(request, "admin_dashboard/home.html", context)


@role_required(*MARKETING_ROLES)
def reports_view(request):
    # Marketing Managers can view campaign & enquiry summary metrics without private student academic tables
    enquiry_stats = list(Enquiry.objects.values("status").annotate(count=Count("id")).order_by("status"))
    campaign_stats = list(MarketingCampaign.objects.values("status").annotate(count=Count("id")).order_by("status"))
    reminder_stats = list(
        NotificationLog.objects.filter(notification_type=NotificationLog.NotificationType.CLASS_REMINDER)
        .values("status")
        .annotate(count=Count("id"))
    )

    is_ops = request.user.is_admin_staff
    enrolments_by_course = []
    test_summary = {}
    payment_summary = {}
    if is_ops:
        enrolments_by_course = list(
            Enrolment.objects.filter(status=Enrolment.Status.ACTIVE)
            .values("course__title")
            .annotate(count=Count("id"))
            .order_by("-count")[:8]
        )
        test_summary = {
            "total_tests": MockTest.objects.count(),
            "total_attempts": TestAttempt.objects.filter(
                status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
            ).count(),
            "avg_accuracy": round(
                float(
                    TestAttempt.objects.filter(
                        status__in=[TestAttempt.Status.SUBMITTED, TestAttempt.Status.AUTO_SUBMITTED]
                    ).aggregate(avg=Avg("accuracy_percent"))["avg"]
                    or 0
                ),
                1,
            ),
        }
        payment_summary = PaymentRecord.objects.filter(
            status__in=[PaymentRecord.Status.PAID, PaymentRecord.Status.PARTIAL]
        ).aggregate(
            collected=Sum("amount_paid"),
            billed=Sum("total_fee"),
        )

    chart_payload = {
        "enquiry_labels": [row["status"].title() for row in enquiry_stats],
        "enquiry_counts": [row["count"] for row in enquiry_stats],
        "course_labels": [row["course__title"] for row in enrolments_by_course],
        "course_counts": [row["count"] for row in enrolments_by_course],
        "reminder_labels": [row["status"].title() for row in reminder_stats],
        "reminder_counts": [row["count"] for row in reminder_stats],
    }

    return render(
        request,
        "admin_dashboard/reports.html",
        {
            "total_students": StudentProfile.objects.count() if is_ops else None,
            "active_courses": Course.objects.filter(is_active=True, is_published=True).count(),
            "batch_count": Batch.objects.filter(is_active=True).count(),
            "total_enquiries": Enquiry.objects.count(),
            "admitted_enquiries": Enquiry.objects.filter(status=Enquiry.Status.ADMITTED).count(),
            "total_campaigns": MarketingCampaign.objects.count(),
            "total_materials": Material.objects.filter(is_active=True).count(),
            "enquiry_stats": enquiry_stats,
            "campaign_stats": campaign_stats,
            "reminder_stats": reminder_stats,
            "enrolments_by_course": enrolments_by_course,
            "test_summary": test_summary,
            "payment_summary": payment_summary,
            "chart_data": chart_payload,
            "is_ops": is_ops,
        },
    )


@role_required(*OPS_ROLES)
def export_report_csv_view(request, report_type):
    if report_type not in {"enquiries", "reminders", "marketing"}:
        raise Http404("Unknown report type.")
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="ambition_{report_type}_report.csv"'
    writer = csv.writer(response)

    if report_type == "enquiries":
        writer.writerow(["ID", "Student Name", "Mobile", "Exam Interest", "Course", "Mode", "Status", "Created At"])
        for e in Enquiry.objects.select_related("preferred_course"):
            writer.writerow([
                e.id,
                sanitize_csv_cell(e.student_name),
                sanitize_csv_cell(e.mobile_number),
                sanitize_csv_cell(e.interested_exam),
                sanitize_csv_cell(e.course_display),
                e.learning_mode,
                e.status,
                e.created_at,
            ])
    elif report_type == "reminders":
        writer.writerow(["ID", "Student", "Channel", "Recipient", "Status", "Provider", "Sent At"])
        for n in NotificationLog.objects.select_related("recipient_user"):
            writer.writerow([
                n.id,
                sanitize_csv_cell(n.recipient_user.display_name),
                n.channel,
                sanitize_csv_cell(n.recipient_address),
                n.status,
                sanitize_csv_cell(n.provider_name),
                n.sent_at,
            ])
    else:
        writer.writerow(["Campaign", "Type", "Segment", "Channel", "Status", "Targeted", "Sent", "Failed", "Simulation"])
        for c in MarketingCampaign.objects.all():
            writer.writerow([
                sanitize_csv_cell(c.name),
                c.campaign_type,
                c.audience_segment,
                c.channel,
                c.status,
                c.total_targeted,
                c.sent_count,
                c.failed_count,
                c.is_simulation,
            ])

    return response


def _sync_ambition_site_and_institution(request, updated_site: SiteSetting):
    """Sync AMBITION SiteSetting changes to the AMBITION Institution sender record."""
    if updated_site.contact_phone and updated_site.contact_email:
        updated_site.is_setup_completed = True
        updated_site.save(update_fields=["is_setup_completed", "updated_at"])
    inst = Institution.objects.filter(slug="ambition-academy").first() or getattr(request.user, "institution", None)
    if not inst and updated_site.contact_email:
        inst = Institution.objects.create(
            slug="ambition-academy",
            name=updated_site.institute_name or "AMBITION Government Job Academy",
            sender_email=updated_site.contact_email,
            contact_phone=updated_site.contact_phone,
            location_label=updated_site.location_label,
            is_active=True,
        )
    elif inst:
        if updated_site.contact_email:
            inst.sender_email = updated_site.contact_email
        inst.name = updated_site.institute_name
        inst.contact_phone = updated_site.contact_phone
        inst.location_label = updated_site.location_label
        inst.save()


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def ambition_setup_view(request):
    """Dedicated Details & Logo setup page with independent working sections."""
    site = SiteSetting.get_solo()
    form = SiteSettingForm(instance=site)
    branding_form = SiteBrandingForm(instance=site)
    contact_form = SiteContactForm(instance=site)
    homepage_form = SiteHomepageContentForm(instance=site)
    social_form = SiteSocialLinksForm(instance=site)
    fee_form = SiteFeeSettingsForm(instance=site)
    razorpay_form = SiteRazorpayForm(instance=site)
    switches_form = SitePaymentSwitchesForm(instance=site)

    if request.method == "POST":
        section = (request.POST.get("section") or "all").strip()
        section_map = {
            "branding": (SiteBrandingForm, "branding_form", "Institute branding and logo updated."),
            "contact": (SiteContactForm, "contact_form", "Contact, WhatsApp, and address details updated."),
            "homepage": (SiteHomepageContentForm, "homepage_form", "Homepage Hero and About content updated."),
            "social": (SiteSocialLinksForm, "social_form", "Official social media links updated."),
            "fees": (SiteFeeSettingsForm, "fee_form", "Default Admission Fee and Monthly Fee updated."),
            "razorpay": (SiteRazorpayForm, "razorpay_form", "Razorpay API & linked bank settlement settings saved."),
        }
        if section in section_map:
            form_cls, attr_name, ok_msg = section_map[section]
            bound_form = form_cls(request.POST, request.FILES, instance=site)
            if attr_name == "branding_form":
                branding_form = bound_form
            elif attr_name == "contact_form":
                contact_form = bound_form
            elif attr_name == "homepage_form":
                homepage_form = bound_form
            elif attr_name == "social_form":
                social_form = bound_form
            elif attr_name == "fee_form":
                fee_form = bound_form
            elif attr_name == "razorpay_form":
                razorpay_form = bound_form

            if bound_form.is_valid():
                updated_site = bound_form.save()
                _sync_ambition_site_and_institution(request, updated_site)
                AuditLog.record(
                    request,
                    "AMBITION_PROFILE_UPDATED",
                    f"Updated AMBITION {section} settings.",
                    "SiteSetting",
                    site.id,
                )
                messages.success(request, ok_msg)
                return redirect("dashboard:setup")
            messages.error(request, f"Could not update {section} details. Please check the errors below.")
        else:
            form = SiteSettingForm(request.POST, request.FILES, instance=site)
            if form.is_valid():
                updated_site = form.save()
                _sync_ambition_site_and_institution(request, updated_site)
                AuditLog.record(
                    request,
                    "AMBITION_PROFILE_UPDATED",
                    "Updated AMBITION details and branding/logo.",
                    "SiteSetting",
                    site.id,
                )
                messages.success(request, "AMBITION institute details and logo saved successfully.")
                return redirect("dashboard:setup")
            messages.error(request, "Could not save details. Please check the errors below.")

    return render(
        request,
        "admin_dashboard/setup.html",
        {
            "form": form,
            "branding_form": branding_form,
            "contact_form": contact_form,
            "homepage_form": homepage_form,
            "social_form": social_form,
            "fee_form": fee_form,
            "razorpay_form": razorpay_form,
            "switches_form": switches_form,
            "razorpay_cfg": get_razorpay_config(),
            "site": site,
        },
    )


@role_required(*CONTENT_ROLES)
@require_http_methods(["GET", "POST"])
def site_settings_view(request):
    site = SiteSetting.get_solo()
    edit_faq_id = parse_int_id(request.GET.get("edit_faq"))
    edit_testimonial_id = parse_int_id(request.GET.get("edit_testimonial"))
    editing_faq = get_object_or_404(FAQ, pk=edit_faq_id) if edit_faq_id else None
    editing_testimonial = get_object_or_404(Testimonial, pk=edit_testimonial_id) if edit_testimonial_id else None

    site_form = SiteSettingForm(instance=site)
    fee_form = SiteFeeSettingsForm(instance=site)
    razorpay_form = SiteRazorpayForm(instance=site)
    switches_form = SitePaymentSwitchesForm(instance=site)
    faq_form = FAQForm(instance=editing_faq)
    testimonial_form = TestimonialForm(instance=editing_testimonial)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_site":
            if not request.user.is_admin_staff:
                raise PermissionDenied("Only Administrators can modify institute settings.")
            site_form = SiteSettingForm(request.POST, request.FILES, instance=site)
            if site_form.is_valid():
                updated_site = site_form.save()
                _sync_ambition_site_and_institution(request, updated_site)
                AuditLog.record(request, "SITE_SETTINGS_UPDATED", "Updated SiteSetting configuration.", "SiteSetting", site.id)
                messages.success(request, "Website settings and branding saved.")
                return redirect("dashboard:settings")
            messages.error(request, "Could not save Website Settings. Please check the errors below.")
        elif action == "save_fees":
            if not request.user.is_admin_staff:
                raise PermissionDenied("Only Administrators can modify institute fee settings.")
            fee_form = SiteFeeSettingsForm(request.POST, instance=site)
            if fee_form.is_valid():
                fee_form.save()
                AuditLog.record(
                    request,
                    "FEE_SETTINGS_UPDATED",
                    f"Updated default Admission Fee (INR {site.default_admission_fee}) & Monthly Fee (INR {site.default_monthly_fee}).",
                    "SiteSetting",
                    site.id,
                )
                messages.success(request, "Institute Admission Fee and Monthly Fee defaults saved.")
                return redirect("dashboard:settings")
            messages.error(request, "Could not update fee defaults. Please check the entered amounts.")
        elif action == "save_razorpay":
            if not request.user.is_admin_staff:
                raise PermissionDenied("Only Administrators can configure Razorpay API & bank settings.")
            razorpay_form = SiteRazorpayForm(request.POST, instance=site)
            if razorpay_form.is_valid():
                razorpay_form.save()
                AuditLog.record(
                    request,
                    "RAZORPAY_SETTINGS_UPDATED",
                    f"Updated Razorpay API & bank settlement config (Bank: {site.settlement_bank_name or '-'} {site.settlement_account_masked or '-'}).",
                    "SiteSetting",
                    site.id,
                )
                messages.success(request, "Razorpay API & linked bank settlement settings saved.")
                return redirect("dashboard:settings")
            messages.error(request, "Could not save Razorpay settings. Please check the fields below.")
        elif action == "save_payment_switches":
            if not request.user.is_admin_staff:
                raise PermissionDenied("Only Administrators can control payment method switches.")
            switches_form = SitePaymentSwitchesForm(request.POST, instance=site)
            if switches_form.is_valid():
                switches_form.save()
                AuditLog.record(
                    request,
                    "PAYMENT_SWITCHES_UPDATED",
                    f"Updated payment switches (Razorpay={site.razorpay_enabled}, GPay={site.enable_google_pay}, Cash={site.enable_cash}).",
                    "SiteSetting",
                    site.id,
                )
                messages.success(request, "Payment method switches updated across Student & Admin portals.")
                return redirect("dashboard:settings")
        elif action == "test_razorpay":
            if not request.user.is_admin_staff:
                raise PermissionDenied("Only Administrators can test Razorpay API connectivity.")
            ok, msg = test_razorpay_connection()
            if ok:
                messages.success(request, msg)
            else:
                messages.warning(request, msg)
            return redirect("dashboard:settings")
        elif action in {"add_faq", "save_faq"}:
            fid = parse_int_id(request.POST.get("faq_id"))
            target_faq = get_object_or_404(FAQ, pk=fid) if fid else None
            editing_faq = target_faq
            faq_form = FAQForm(request.POST, instance=target_faq)
            if faq_form.is_valid():
                faq = faq_form.save()
                AuditLog.record(
                    request,
                    "FAQ_UPDATED" if target_faq else "FAQ_CREATED",
                    f"{'Updated' if target_faq else 'Created'} FAQ: {faq.question[:60]}",
                    "FAQ",
                    faq.id,
                )
                messages.success(request, "FAQ updated." if target_faq else "FAQ added.")
                return redirect("dashboard:settings")
        elif action == "delete_faq":
            fid = parse_int_id(request.POST.get("faq_id"))
            faq = get_object_or_404(FAQ, pk=fid)
            faq.delete()
            messages.info(request, "FAQ removed.")
            return redirect("dashboard:settings")
        elif action in {"add_testimonial", "save_testimonial"}:
            tid = parse_int_id(request.POST.get("testimonial_id"))
            target_t = get_object_or_404(Testimonial, pk=tid) if tid else None
            editing_testimonial = target_t
            testimonial_form = TestimonialForm(request.POST, request.FILES, instance=target_t)
            if testimonial_form.is_valid():
                t = testimonial_form.save(commit=False)
                if not t.created_by:
                    t.created_by = request.user
                t.save()
                messages.success(request, "Testimonial updated." if target_t else "Testimonial saved.")
                return redirect("dashboard:settings")
        elif action == "delete_testimonial":
            tid = parse_int_id(request.POST.get("testimonial_id"))
            t = get_object_or_404(Testimonial, pk=tid)
            t.delete()
            messages.info(request, "Testimonial deleted.")
            return redirect("dashboard:settings")
        elif action == "update_user_role":
            if not request.user.is_super_admin:
                raise PermissionDenied("Only Super Admin can modify staff roles.")
            uid = parse_int_id(request.POST.get("user_id"))
            target_user = get_object_or_404(User, pk=uid)
            if target_user.is_superuser:
                messages.error(request, f"Cannot change role of superuser account '{target_user.email}'.")
                return redirect("dashboard:settings")
            new_role = request.POST.get("role")
            if new_role in dict(User.Role.choices):
                target_user.role = new_role
                target_user.save()
                if new_role == User.Role.STUDENT and not hasattr(target_user, "student_profile"):
                    StudentProfile.objects.create(
                        user=target_user,
                        full_name=target_user.display_name,
                        mobile=target_user.mobile_number or "9000000000",
                        privacy_acknowledged_at=timezone.now(),
                    )
                AuditLog.record(request, "USER_ROLE_CHANGED", f"Changed {target_user.email} role to {new_role}", "User", target_user.id)
                messages.success(request, f"Updated role for {target_user.email}.")
            return redirect("dashboard:settings")

    faqs = FAQ.objects.all()
    testimonials = Testimonial.objects.all()
    staff_users = User.objects.exclude(role=User.Role.STUDENT).order_by("role", "email")
    audit_logs = AuditLog.objects.select_related("actor")[:25]

    return render(
        request,
        "admin_dashboard/settings.html",
        {
            "site_form": site_form,
            "fee_form": fee_form,
            "razorpay_form": razorpay_form,
            "switches_form": switches_form,
            "razorpay_cfg": get_razorpay_config(),
            "site": site,
            "faq_form": faq_form,
            "testimonial_form": testimonial_form,
            "editing_faq": editing_faq,
            "editing_testimonial": editing_testimonial,
            "faqs": faqs,
            "testimonials": testimonials,
            "staff_users": staff_users,
            "role_choices": User.Role.choices,
            "audit_logs": audit_logs,
        },
    )
