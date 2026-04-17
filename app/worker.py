import logging

from celery import Celery

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

celery_app = Celery(
    "missed_call_ai",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


FOLLOWUP_MESSAGES = {
    "10min": "Hey! Just checking in — did you still need help? We're here for you. 😊",
    "24hr": "Hi again! We'd love to help you out. Feel free to reply anytime, or book directly here: {booking_link}",
    "48hr": "Last check-in! We don't want you to miss out. Book your appointment here and we'll take great care of you: {booking_link}",
}


@celery_app.task(name="send_followup", bind=True, max_retries=3)
def send_followup(self, followup_job_id: int):
    """Send a scheduled follow-up SMS if the lead hasn't responded/booked/opted out."""
    # Import inside task to avoid circular imports and ensure fresh DB session
    from app.database import SessionLocal
    from app.models import FollowupJob, Lead
    from app.services.twilio_svc import send_sms

    db = SessionLocal()
    try:
        job = db.query(FollowupJob).filter(FollowupJob.id == followup_job_id).first()
        if not job:
            logger.warning(f"Follow-up job {followup_job_id} not found")
            return

        # Skip if already sent/cancelled
        if job.status != "pending":
            logger.info(f"Follow-up job {followup_job_id} is {job.status}, skipping")
            return

        lead = db.query(Lead).filter(Lead.id == job.lead_id).first()
        if not lead:
            logger.warning(f"Lead {job.lead_id} not found for follow-up")
            return

        # Skip if lead has responded, booked, or opted out
        if lead.status in ("engaged", "booked", "opted_out"):
            job.status = "cancelled"
            db.commit()
            logger.info(f"Lead {lead.id} is {lead.status}, cancelling follow-up")
            return

        # Build follow-up message
        client = lead.client
        template = FOLLOWUP_MESSAGES.get(job.followup_type, FOLLOWUP_MESSAGES["10min"])
        body = template.format(booking_link=client.booking_link)

        # Send SMS
        send_sms(to=lead.phone, from_=client.twilio_number, body=body)

        # Log the message
        from app.models import Message
        msg = Message(lead_id=lead.id, direction="outbound", body=body)
        db.add(msg)

        job.status = "sent"
        db.commit()
        logger.info(f"Follow-up '{job.followup_type}' sent to lead {lead.id}")

    except Exception as exc:
        db.rollback()
        logger.error(f"Follow-up task failed: {exc}")
        raise self.retry(exc=exc, countdown=60)
    finally:
        db.close()
