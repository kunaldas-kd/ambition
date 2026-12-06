"""Admin Dashboard views for Automated Next-Day Class Reminders, Marketing Campaigns, and Notifications."""
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from accounts.models import User
from core.models import AuditLog
from core.permissions import role_required
from core.services import resolve_institution_sender
from core.validators import parse_int_id
from marketing.models import CampaignRecipient, CommunicationConsent, MarketingCampaign
from marketing.services import execute_campaign, resolve_campaign_consents
from notifications.models import NotificationLog, NotificationTemplate, ReminderSetting
from notifications.providers import get_channel_configuration_status, get_provider
from notifications.services import retry_failed_notification, send_next_day_reminders

from .forms import MarketingCampaignForm, NotificationTemplateForm, ReminderSettingForm

OPS_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN)
MARKETING_ROLES = (User.Role.SUPER_ADMIN, User.Role.ADMIN, User.Role.MARKETING_MANAGER)


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def reminders_manage_view(request):
    setting = ReminderSetting.get_solo()
    edit_template_id = parse_int_id(request.GET.get("edit_template"))
    editing_template = get_object_or_404(NotificationTemplate, pk=edit_template_id) if edit_template_id else None
    setting_form = ReminderSettingForm(instance=setting)
    template_form = NotificationTemplateForm(instance=editing_template)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_settings":
            setting_form = ReminderSettingForm(request.POST, instance=setting)
            if setting_form.is_valid():
                setting_form.save()
                AuditLog.record(request, "REMINDER_SETTINGS_UPDATED", "Updated ReminderSetting configuration.", "ReminderSetting", setting.id)
                messages.success(request, "Next-day class reminder settings saved.")
                return redirect("dashboard:reminders")
        elif action == "save_template":
            tid = parse_int_id(request.POST.get("template_id"))
            target = get_object_or_404(NotificationTemplate, pk=tid) if tid else None
            editing_template = target
            template_form = NotificationTemplateForm(request.POST, instance=target)
            if template_form.is_valid():
                t = template_form.save()
                messages.success(request, f"Notification template '{t.name}' saved.")
                return redirect("dashboard:reminders")
        elif action == "delete_template":
            get_object_or_404(NotificationTemplate, pk=parse_int_id(request.POST.get("template_id"))).delete()
            messages.info(request, "Notification template deleted.")
            return redirect("dashboard:reminders")
        elif action == "run_now":
            tomorrow = timezone.localdate() + timedelta(days=1)
            summary = send_next_day_reminders(target_date=tomorrow, force=True)
            AuditLog.record(
                request,
                "REMINDERS_TRIGGERED",
                f"Triggered next-day reminders for {tomorrow}: {summary}",
                "ReminderSetting",
                setting.id,
            )
            messages.success(
                request,
                f"Reminder run completed for {tomorrow}: {summary['sessions']} session(s), "
                f"{summary['sent']} sent, {summary['simulated']} simulated, "
                f"{summary['failed']} failed, {summary['skipped_duplicate']} duplicate(s) prevented.",
            )
            return redirect("dashboard:reminders")
        elif action == "retry_failed":
            log = get_object_or_404(NotificationLog, pk=parse_int_id(request.POST.get("log_id")))
            updated = retry_failed_notification(log)
            messages.info(request, f"Retry result for {updated.recipient_address}: {updated.get_status_display()}.")
            return redirect("dashboard:reminders")

    logs_qs = NotificationLog.objects.filter(
        notification_type=NotificationLog.NotificationType.CLASS_REMINDER
    ).select_related("recipient_user", "class_session", "class_session__batch")
    status_filter = request.GET.get("status") or ""
    if status_filter:
        logs_qs = logs_qs.filter(status=status_filter)

    paginator = Paginator(logs_qs, 20)
    templates = NotificationTemplate.objects.all()
    channel_status = get_channel_configuration_status()
    active_inst, active_sender_email, _ = resolve_institution_sender(user=request.user)

    return render(
        request,
        "admin_dashboard/reminders.html",
        {
            "setting": setting,
            "setting_form": setting_form,
            "template_form": template_form,
            "editing_template": editing_template,
            "templates": templates,
            "page_obj": paginator.get_page(request.GET.get("page")),
            "channel_status": channel_status,
            "status_choices": NotificationLog.Status.choices,
            "selected_status": status_filter,
            "active_institution": active_inst,
            "active_sender_email": active_sender_email,
        },
    )


@role_required(*MARKETING_ROLES)
@require_http_methods(["GET", "POST"])
def marketing_manage_view(request):
    edit_id = parse_int_id(request.GET.get("edit"))
    editing_campaign = get_object_or_404(MarketingCampaign, pk=edit_id) if edit_id else None
    form = MarketingCampaignForm(instance=editing_campaign)
    selected_id = parse_int_id(request.GET.get("campaign") or request.POST.get("campaign_id") or edit_id)
    selected_campaign = MarketingCampaign.objects.filter(pk=selected_id).first() if selected_id else MarketingCampaign.objects.first()

    if request.method == "POST":
        action = request.POST.get("action")
        if action in {"create_campaign", "save_campaign"}:
            cid = parse_int_id(request.POST.get("campaign_id"))
            target = get_object_or_404(MarketingCampaign, pk=cid) if cid else None
            editing_campaign = target
            form = MarketingCampaignForm(request.POST, instance=target)
            if form.is_valid():
                c = form.save(commit=False)
                if not c.created_by:
                    c.created_by = request.user
                if not c.institution:
                    c.institution = getattr(request.user, "administered_institution", None) or request.user.institution
                if c.scheduled_for and c.status == MarketingCampaign.Status.DRAFT:
                    c.status = MarketingCampaign.Status.SCHEDULED
                c.save()
                AuditLog.record(
                    request,
                    "CAMPAIGN_UPDATED" if target else "CAMPAIGN_CREATED",
                    f"{'Updated' if target else 'Created'} marketing campaign '{c.name}'",
                    "MarketingCampaign",
                    c.id,
                )
                messages.success(request, f"Campaign '{c.name}' {'updated' if target else 'created'}.")
                return redirect(f"/dashboard/marketing/?campaign={c.id}")
        elif action == "delete_campaign":
            c = get_object_or_404(MarketingCampaign, pk=parse_int_id(request.POST.get("campaign_id")))
            name = c.name
            c.delete()
            messages.info(request, f"Campaign '{name}' deleted.")
            return redirect("dashboard:marketing")
        elif action in {"approve", "pause", "cancel", "schedule_now"}:
            c = get_object_or_404(MarketingCampaign, pk=parse_int_id(request.POST.get("campaign_id")))
            if action == "approve":
                c.status = MarketingCampaign.Status.APPROVED
                c.save(update_fields=["status", "updated_at"])
                messages.success(request, f"Campaign '{c.name}' approved.")
            elif action == "schedule_now":
                c.status = MarketingCampaign.Status.SCHEDULED
                if not c.scheduled_for:
                    c.scheduled_for = timezone.now()
                c.save(update_fields=["status", "scheduled_for", "updated_at"])
                messages.success(request, f"Campaign '{c.name}' scheduled for automated execution.")
            elif action == "pause":
                c.status = MarketingCampaign.Status.PAUSED
                c.save(update_fields=["status", "updated_at"])
                messages.info(request, f"Campaign '{c.name}' paused.")
            elif action == "cancel":
                c.status = MarketingCampaign.Status.CANCELLED
                c.save(update_fields=["status", "updated_at"])
                messages.warning(request, f"Campaign '{c.name}' cancelled.")
            return redirect(f"/dashboard/marketing/?campaign={c.id}")
        elif action == "send_test":
            c = get_object_or_404(MarketingCampaign, pk=parse_int_id(request.POST.get("campaign_id")))
            test_target = (request.POST.get("test_recipient") or "").strip()
            if not test_target:
                messages.error(request, "Enter a test email or mobile number.")
            else:
                provider = get_provider(c.channel)
                _, sender_email, from_email = resolve_institution_sender(
                    institution=c.institution, course=c.target_course, user=request.user
                )
                res = provider.send(
                    test_target,
                    c.subject or c.name,
                    c.message_body,
                    from_email=from_email,
                    reply_to=[sender_email] if "@" in sender_email else None,
                )
                messages.info(request, f"Test send ({res.provider_name}, sender: {sender_email}): {res.status.upper()} {res.error_message}")
            return redirect(f"/dashboard/marketing/?campaign={c.id}")
        elif action in {"execute_campaign", "simulate_campaign"}:
            c = get_object_or_404(MarketingCampaign, pk=parse_int_id(request.POST.get("campaign_id")))
            if c.status == MarketingCampaign.Status.CANCELLED:
                messages.error(request, f"Cancelled campaign '{c.name}' cannot be executed.")
                return redirect(f"/dashboard/marketing/?campaign={c.id}")
            force_sim = action == "simulate_campaign"
            execute_campaign(c, force_simulation=force_sim)
            AuditLog.record(
                request,
                "CAMPAIGN_EXECUTED",
                f"Executed campaign '{c.name}' (simulation={c.is_simulation}, targeted={c.total_targeted}, sent={c.sent_count})",
                "MarketingCampaign",
                c.id,
            )
            mode_label = "Simulation Mode" if c.is_simulation else "Live Mode"
            messages.success(
                request,
                f"Campaign '{c.name}' finished in {mode_label}: {c.sent_count} processed, {c.failed_count} failed out of {c.total_targeted} opted-in recipient(s).",
            )
            return redirect(f"/dashboard/marketing/?campaign={c.id}")

    campaigns = MarketingCampaign.objects.select_related("target_course", "target_batch").all()
    eligible_preview = resolve_campaign_consents(selected_campaign) if selected_campaign else []
    recipient_logs = selected_campaign.recipients.all()[:30] if selected_campaign else CampaignRecipient.objects.none()
    consents = CommunicationConsent.objects.all()[:25]
    analytics = MarketingCampaign.objects.aggregate(
        total_sent=Sum("sent_count"),
        total_failed=Sum("failed_count"),
        total_clicks=Sum("click_count"),
        total_leads=Sum("enquiry_response_count"),
    )

    active_inst, active_sender_email, _ = resolve_institution_sender(
        institution=selected_campaign.institution if selected_campaign else None,
        course=selected_campaign.target_course if selected_campaign else None,
        user=request.user,
    )

    return render(
        request,
        "admin_dashboard/marketing.html",
        {
            "form": form,
            "editing_campaign": editing_campaign,
            "campaigns": campaigns,
            "selected_campaign": selected_campaign,
            "eligible_preview_count": len(eligible_preview),
            "recipient_logs": recipient_logs,
            "consents": consents,
            "opted_out_count": CommunicationConsent.objects.filter(opted_out=True).count(),
            "analytics": analytics,
            "channel_status": get_channel_configuration_status(),
            "active_institution": active_inst,
            "active_sender_email": active_sender_email,
        },
    )


@role_required(*OPS_ROLES)
@require_http_methods(["GET", "POST"])
def notifications_center_view(request):
    if request.method == "POST":
        target_role = request.POST.get("target_role", User.Role.STUDENT)
        subject = (request.POST.get("subject") or "").strip()
        body = (request.POST.get("body") or "").strip()
        if subject and body:
            users = User.objects.filter(is_active=True, role=target_role)
            _, sender_email, _ = resolve_institution_sender(user=request.user)
            created = 0
            for u in users:
                NotificationLog.objects.create(
                    recipient_user=u,
                    notification_type=NotificationLog.NotificationType.SYSTEM,
                    channel=NotificationLog.Channel.IN_APP,
                    sender_email=sender_email,
                    recipient_address=f"user:{u.id}",
                    subject=subject,
                    message_body=body,
                    status=NotificationLog.Status.SENT,
                    provider_name=f"In-App Announcement ({sender_email})",
                    sent_at=timezone.now(),
                )
                created += 1
            messages.success(request, f"Sent in-app announcement to {created} user(s).")
            return redirect("dashboard:notifications")
        messages.error(request, "Subject and message body are required.")

    logs = NotificationLog.objects.select_related("recipient_user").all()[:50]
    return render(
        request,
        "admin_dashboard/notifications.html",
        {"logs": logs, "role_choices": User.Role.choices},
    )
