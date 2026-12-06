"""Public marketing opt-out / unsubscribe and campaign click tracking."""
from django.contrib import messages
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import CommunicationConsent, MarketingCampaign


@require_http_methods(["GET", "POST"])
def opt_out_view(request, token):
    consent = get_object_or_404(CommunicationConsent, unsubscribe_token=token)
    if request.method == "POST":
        action = request.POST.get("action", "opt_out")
        if action == "opt_out":
            consent.opted_out = True
            consent.allow_email = False
            consent.allow_whatsapp = False
            consent.allow_sms = False
            consent.opted_out_at = timezone.now()
            consent.save()
            messages.success(request, "You have been opted out of all promotional marketing communications.")
        elif action == "update":
            consent.allow_email = bool(request.POST.get("allow_email"))
            consent.allow_whatsapp = bool(request.POST.get("allow_whatsapp"))
            consent.allow_sms = bool(request.POST.get("allow_sms"))
            consent.opted_out = not (consent.allow_email or consent.allow_whatsapp or consent.allow_sms)
            consent.opted_out_at = timezone.now() if consent.opted_out else None
            consent.save()
            messages.success(request, "Your promotional communication preferences have been updated.")
        return redirect("marketing:opt_out", token=token)

    return render(request, "public/marketing_opt_out.html", {"consent": consent})


def campaign_track_view(request, slug):
    campaign = get_object_or_404(MarketingCampaign, tracking_slug=slug)
    MarketingCampaign.objects.filter(pk=campaign.pk).update(click_count=F("click_count") + 1)
    if campaign.target_course and campaign.target_course.is_published and campaign.target_course.is_active:
        return redirect("courses:detail", slug=campaign.target_course.slug)
    return redirect("admissions:admission")
