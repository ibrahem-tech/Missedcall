import logging
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import Lead, FollowupJob

logger = logging.getLogger(__name__)

CADENCE_LABELS = {
    10: "10min",
    1440: "24hr",
    2880: "48hr",
}


def schedule_followups(db: Session, lead: Lead, cadence_minutes: list[int]) -> list[FollowupJob]:
    """Create follow-up job records for a lead based on the client's cadence.

    The actual Celery tasks are dispatched by the worker after these records are created.
    """
    jobs = []
    now = datetime.utcnow()

    for minutes in cadence_minutes:
        label = CADENCE_LABELS.get(minutes, f"{minutes}min")
        job = FollowupJob(
            lead_id=lead.id,
            scheduled_at=now + timedelta(minutes=minutes),
            followup_type=label,
            status="pending",
        )
        db.add(job)
        jobs.append(job)

    db.commit()
    for job in jobs:
        db.refresh(job)

    logger.info(f"Scheduled {len(jobs)} follow-ups for lead {lead.id}")
    return jobs


def cancel_pending_followups(db: Session, lead_id: int) -> int:
    """Cancel all pending follow-up jobs for a lead (e.g. when they respond).

    Returns the number of jobs cancelled.
    """
    from app.worker import celery_app

    jobs = (
        db.query(FollowupJob)
        .filter(FollowupJob.lead_id == lead_id, FollowupJob.status == "pending")
        .all()
    )

    count = 0
    for job in jobs:
        job.status = "cancelled"
        # Revoke the Celery task if it was dispatched
        if job.celery_task_id:
            celery_app.control.revoke(job.celery_task_id, terminate=False)
        count += 1

    db.commit()
    logger.info(f"Cancelled {count} pending follow-ups for lead {lead_id}")
    return count
