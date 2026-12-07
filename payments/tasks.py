"""Celery tasks for automated 25th-of-month student billing."""
import logging

from celery import shared_task

from .services import auto_generate_monthly_bills_as_of

logger = logging.getLogger(__name__)


@shared_task(name="payments.tasks.auto_generate_monthly_bills_task")
def auto_generate_monthly_bills_task():
    result = auto_generate_monthly_bills_as_of()
    logger.info("Auto-generated monthly bills result: %s", result)
    return result
