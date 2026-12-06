"""Marketing audience filtering, consent enforcement, rate-limited sending, and simulation."""
import logging
import time

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from admissions.models import Enquiry
from core.services import resolve_institution_sender
from notifications.providers import get_provider
from students.models import Enrolment

from .models import CampaignRecipient, CommunicationConsent, MarketingCampaign

logger = logging.getLogger(__name__)


def resolve_campaign_consents(campaign: MarketingCampaign) -> list[CommunicationConsent]:
    """
    Resolve eligible CommunicationConsent records for the campaign's audience segment,
    strictly enforcing opt-out and channel-specific consent.
    """
    qs = CommunicationConsent.objects.filter(opted_out=False)

    if campaign.channel == MarketingCampaign.Channel.EMAIL:
        qs = qs.filter(allow_email=True).exclude(email="")
    elif campaign.channel == MarketingCampaign.Channel.WHATSAPP:
        qs = qs.filter(allow_whatsapp=True).exclude(mobile_number="")
    elif campaign.channel == MarketingCampaign.Channel.SMS:
        qs = qs.filter(allow_sms=True).exclude(mobile_number="")

    seg = campaign.audience_segment
    if seg == MarketingCampaign.AudienceSegment.EXISTING_STUDENTS:
        qs = qs.filter(user__isnull=False, user__student_profile__isnull=False, user__is_active=True)
    elif seg == MarketingCampaign.AudienceSegment.PROSPECTIVE_ENQUIRIES:
        qs = qs.filter(enquiry__isnull=False)
    elif seg == MarketingCampaign.AudienceSegment.INTERESTED_ENQUIRIES:
        qs = qs.filter(enquiry__status=Enquiry.Status.INTERESTED)
    elif seg == MarketingCampaign.AudienceSegment.COURSE_SPECIFIC:
        if not campaign.target_course_id:
            return []
        enrolled_user_ids = Enrolment.objects.filter(
            course_id=campaign.target_course_id,
            status=Enrolment.Status.ACTIVE,
            student__user__is_active=True,
        ).values_list("student__user_id", flat=True)
        qs = qs.filter(
            Q(user_id__in=enrolled_user_ids)
            | Q(enquiry__preferred_course_id=campaign.target_course_id)
            | Q(user__student_profile__course_interest_id=campaign.target_course_id, user__is_active=True)
        )
    elif seg == MarketingCampaign.AudienceSegment.SELECTED_BATCH:
        if not campaign.target_batch_id:
            return []
        batch_user_ids = Enrolment.objects.filter(
            batch_id=campaign.target_batch_id,
            status=Enrolment.Status.ACTIVE,
            student__user__is_active=True,
        ).values_list("student__user_id", flat=True)
        qs = qs.filter(user_id__in=batch_user_ids)
    elif seg == MarketingCampaign.AudienceSegment.EXAM_INTEREST:
        kw = (campaign.target_exam_keyword or "").strip()
        if not kw:
            return []
        qs = qs.filter(
            Q(enquiry__interested_exam__icontains=kw)
            | Q(enquiry__preferred_course__title__icontains=kw)
            | Q(user__student_profile__course_interest__category__name__icontains=kw)
            | Q(user__student_profile__course_interest__title__icontains=kw)
        )

    # Deduplicate by target address
    seen = set()
    eligible = []
    for consent in qs.distinct():
        addr = consent.address_for_channel(campaign.channel)
        if addr and addr.lower() not in seen:
            seen.add(addr.lower())
            eligible.append(consent)
    return eligible


def execute_campaign(campaign: MarketingCampaign, force_simulation: bool = False, rate_delay_seconds: float = 0.0) -> MarketingCampaign:
    """Execute a marketing campaign with consent verification, duplicate prevention, and simulation awareness."""
    if campaign.status == MarketingCampaign.Status.CANCELLED:
        return campaign

    provider = get_provider(campaign.channel)
    live_configured = provider.is_configured() if hasattr(provider, "is_configured") else False
    if campaign.channel == MarketingCampaign.Channel.EMAIL and hasattr(provider, "is_smtp_live"):
        live_configured = provider.is_smtp_live()

    simulation_mode = force_simulation or not live_configured
    campaign.is_simulation = simulation_mode
    campaign.status = MarketingCampaign.Status.SENDING
    campaign.save(update_fields=["is_simulation", "status", "updated_at"])

    inst, sender_email, from_email = resolve_institution_sender(
        institution=campaign.institution,
        course=campaign.target_course,
        user=campaign.created_by,
    )
    consents = resolve_campaign_consents(campaign)
    campaign.total_targeted = len(consents)
    sent_or_sim = 0
    failed = 0

    for consent in consents:
        # Refresh status so pausing/cancelling mid-send stops cleanly
        campaign.refresh_from_db(fields=["status"])
        if campaign.status in {MarketingCampaign.Status.PAUSED, MarketingCampaign.Status.CANCELLED}:
            break

        addr = consent.address_for_channel(campaign.channel)
        if not consent.allows_channel(campaign.channel):
            continue

        if CampaignRecipient.objects.filter(campaign=campaign, recipient_address__iexact=addr).exists():
            continue

        try:
            with transaction.atomic():
                rec = CampaignRecipient.objects.create(
                    campaign=campaign,
                    consent=consent,
                    recipient_name=consent.contact_name,
                    recipient_address=addr,
                    status=CampaignRecipient.Status.PENDING,
                )
        except IntegrityError:
            # Already targeted in this campaign; prevent duplicate send
            continue

        body = (
            f"{campaign.message_body}\n\n"
            f"---\nTo opt out of promotional messages from AMBITION, visit: /marketing/opt-out/{consent.unsubscribe_token}/"
        )
        subject = campaign.subject or f"AMBITION Update: {campaign.name}"

        if simulation_mode:
            rec.status = CampaignRecipient.Status.SIMULATED
            rec.provider_response = (
                f"Simulation Mode (Sender: {sender_email}): External provider credentials not configured."
            )
            rec.sent_at = timezone.now()
            rec.save()
            sent_or_sim += 1
        else:
            result = provider.send(
                addr,
                subject,
                body,
                from_email=from_email,
                reply_to=[sender_email] if "@" in sender_email else None,
            )
            if result.status == "sent":
                rec.status = CampaignRecipient.Status.SENT
                rec.provider_response = result.provider_message_id or f"{result.provider_name} ({sender_email})"
                rec.sent_at = timezone.now()
                sent_or_sim += 1
            elif result.status == "simulated":
                rec.status = CampaignRecipient.Status.SIMULATED
                rec.provider_response = f"{result.error_message or result.provider_name} (Sender: {sender_email})"
                rec.sent_at = timezone.now()
                sent_or_sim += 1
            else:
                rec.status = CampaignRecipient.Status.FAILED
                rec.provider_response = result.error_message
                failed += 1
            rec.save()

        if rate_delay_seconds > 0:
            time.sleep(rate_delay_seconds)

    total_sent_or_sim = campaign.recipients.filter(
        status__in=[CampaignRecipient.Status.SENT, CampaignRecipient.Status.SIMULATED]
    ).count()
    total_failed = campaign.recipients.filter(status=CampaignRecipient.Status.FAILED).count()
    campaign.sent_count = total_sent_or_sim
    campaign.failed_count = total_failed
    if campaign.status not in {MarketingCampaign.Status.PAUSED, MarketingCampaign.Status.CANCELLED}:
        if total_failed > 0 and total_sent_or_sim > 0:
            campaign.status = MarketingCampaign.Status.PARTIALLY_FAILED
        elif total_failed > 0 and total_sent_or_sim == 0:
            campaign.status = MarketingCampaign.Status.FAILED
        else:
            campaign.status = MarketingCampaign.Status.SENT
    campaign.save()
    logger.info(
        "Campaign '%s' completed (simulation=%s, targeted=%s, sent=%s, failed=%s)",
        campaign.name,
        campaign.is_simulation,
        campaign.total_targeted,
        campaign.sent_count,
        campaign.failed_count,
    )
    return campaign
