"""Celery tasks for scheduled marketing campaigns."""
from celery import shared_task
from django.utils import timezone

from .models import MarketingCampaign
from .services import execute_campaign


@shared_task(name="marketing.tasks.process_due_campaigns")
def process_due_campaigns():
    """Find scheduled campaigns whose scheduled_for timestamp has passed and execute them."""
    now = timezone.now()
    due_campaigns = MarketingCampaign.objects.filter(
        status=MarketingCampaign.Status.SCHEDULED,
        scheduled_for__lte=now,
    )
    processed = 0
    for campaign in due_campaigns:
        execute_campaign(campaign)
        processed += 1
    return {"processed": processed}


@shared_task(name="marketing.tasks.run_campaign_async")
def run_campaign_async(campaign_id: int, force_simulation: bool = False):
    campaign = MarketingCampaign.objects.get(pk=campaign_id)
    execute_campaign(campaign, force_simulation=force_simulation)
    return {
        "campaign_id": campaign.id,
        "status": campaign.status,
        "sent_count": campaign.sent_count,
        "failed_count": campaign.failed_count,
        "is_simulation": campaign.is_simulation,
    }
