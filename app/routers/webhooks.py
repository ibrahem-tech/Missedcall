import logging
from datetime import datetime
from typing import Optional, Tuple

from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Client, Lead, Message
from app.services import twilio_svc, openai_svc
from app.services.followup_svc import schedule_followups, cancel_pending_followups
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])

TWIML_CONTENT_TYPE = "application/xml"

# Compliance: first SMS includes opt-out language
INITIAL_SMS = (
    "Hey! Sorry we missed your call. How can we help you today?\n\n"
    "Reply STOP to opt out."
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _find_client_by_twilio_number(db: Session, phone: str) -> "Optional[Client]":
    """Look up which client owns a Twilio number."""
    return db.query(Client).filter(Client.twilio_number == phone).first()


def _get_or_create_lead(db: Session, client: Client, caller_phone: str) -> Tuple[Lead, bool]:
    """Find an existing lead or create a new one. Returns (lead, is_new)."""
    lead = (
        db.query(Lead)
        .filter(Lead.client_id == client.id, Lead.phone == caller_phone)
        .first()
    )
    if lead:
        return lead, False

    lead = Lead(client_id=client.id, phone=caller_phone, status="new")
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead, True


# ---------------------------------------------------------------------------
# POST /api/webhooks/voice-inbound
# Twilio hits this when a call comes in to the tracking number.
# We return TwiML that forwards to the client's real number with a status callback.
# ---------------------------------------------------------------------------
@router.post("/voice-inbound")
async def voice_inbound(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    called_number = form.get("Called", "")
    caller_number = form.get("From", "")

    client = _find_client_by_twilio_number(db, called_number)
    if not client:
        logger.warning(f"No client found for number {called_number}")
        # Return empty TwiML to hang up gracefully
        return Response(
            content="<Response><Say>Sorry, this number is not configured.</Say></Response>",
            media_type=TWIML_CONTENT_TYPE,
        )

    # Build callback URL for when the forwarded call ends
    status_callback = f"{settings.base_url}/api/webhooks/call-status"

    twiml = f"""<Response>
  <Dial action="{status_callback}" timeout="20" callerId="{called_number}">
    <Number statusCallbackEvent="completed no-answer busy failed"
            statusCallback="{status_callback}"
            statusCallbackMethod="POST">
      {client.forward_to_number}
    </Number>
  </Dial>
</Response>"""

    logger.info(f"Forwarding call from {caller_number} to {client.forward_to_number}")
    return Response(content=twiml, media_type=TWIML_CONTENT_TYPE)


# ---------------------------------------------------------------------------
# POST /api/webhooks/call-status
# Twilio fires this after the forwarded call completes.
# If it was missed (no-answer, busy, failed), we trigger the SMS flow.
# ---------------------------------------------------------------------------
@router.post("/call-status")
async def call_status(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    call_status = form.get("CallStatus", "") or form.get("DialCallStatus", "")
    called_number = form.get("Called", "") or form.get("To", "")
    caller_number = form.get("From", "") or form.get("Caller", "")

    logger.info(f"Call status: {call_status} | From: {caller_number} | To: {called_number}")

    # Only act on missed calls
    if call_status not in ("no-answer", "busy", "failed", "canceled"):
        return {"status": "ignored", "reason": f"call was {call_status}"}

    client = _find_client_by_twilio_number(db, called_number)
    if not client:
        logger.warning(f"No client for {called_number} in call-status")
        return {"status": "error", "reason": "no client found"}

    # Create or find lead
    lead, is_new = _get_or_create_lead(db, client, caller_number)

    # Don't re-message opted-out leads
    if lead.status == "opted_out":
        return {"status": "skipped", "reason": "lead opted out"}

    # Send instant SMS
    twilio_svc.send_sms(to=lead.phone, from_=client.twilio_number, body=INITIAL_SMS)

    # Log the outbound message
    msg = Message(lead_id=lead.id, direction="outbound", body=INITIAL_SMS)
    db.add(msg)
    db.commit()

    # Schedule follow-ups via Celery
    jobs = schedule_followups(db, lead, client.cadence_minutes)
    _dispatch_followup_tasks(jobs)

    logger.info(f"Missed call flow triggered for lead {lead.id} (client: {client.business_name})")
    return {"status": "ok", "lead_id": lead.id}


# ---------------------------------------------------------------------------
# POST /api/webhooks/sms-inbound
# Twilio fires this when a lead replies via SMS.
# We run the AI conversation and send back a response.
# ---------------------------------------------------------------------------
@router.post("/sms-inbound")
async def sms_inbound(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    from_number = form.get("From", "")
    to_number = form.get("To", "")
    body = form.get("Body", "").strip()

    client = _find_client_by_twilio_number(db, to_number)
    if not client:
        logger.warning(f"No client for number {to_number} in sms-inbound")
        return Response(content="<Response></Response>", media_type=TWIML_CONTENT_TYPE)

    # Find or create lead
    lead, _ = _get_or_create_lead(db, client, from_number)

    # Handle STOP / opt-out
    if openai_svc.is_stop_message(body):
        lead.status = "opted_out"
        db.commit()
        cancel_pending_followups(db, lead.id)
        twilio_svc.send_sms(
            to=lead.phone,
            from_=client.twilio_number,
            body="You've been unsubscribed. Reply START to opt back in.",
        )
        return Response(content="<Response></Response>", media_type=TWIML_CONTENT_TYPE)

    # Handle START / opt-back-in
    if openai_svc.is_start_message(body):
        lead.status = "new"
        db.commit()
        twilio_svc.send_sms(
            to=lead.phone,
            from_=client.twilio_number,
            body="Welcome back! How can we help you today?",
        )
        return Response(content="<Response></Response>", media_type=TWIML_CONTENT_TYPE)

    # Don't respond to opted-out leads
    if lead.status == "opted_out":
        return Response(content="<Response></Response>", media_type=TWIML_CONTENT_TYPE)

    # Log the inbound message
    inbound_msg = Message(lead_id=lead.id, direction="inbound", body=body)
    db.add(inbound_msg)

    # Update lead status
    if lead.status == "new":
        lead.status = "engaged"

    db.commit()

    # Cancel pending follow-ups since lead responded
    cancel_pending_followups(db, lead.id)

    # Load last 10 messages for context
    recent_messages = (
        db.query(Message)
        .filter(Message.lead_id == lead.id)
        .order_by(Message.sent_at.asc())
        .limit(10)
        .all()
    )

    # Generate AI response
    ai_reply = openai_svc.generate_response(client, recent_messages, body)

    # Send AI response
    twilio_svc.send_sms(to=lead.phone, from_=client.twilio_number, body=ai_reply)

    # Log outbound
    outbound_msg = Message(lead_id=lead.id, direction="outbound", body=ai_reply)
    db.add(outbound_msg)
    db.commit()

    logger.info(f"AI conversation with lead {lead.id}: '{body[:50]}' -> '{ai_reply[:50]}'")
    return Response(content="<Response></Response>", media_type=TWIML_CONTENT_TYPE)


# ---------------------------------------------------------------------------
# Helper: dispatch Celery tasks for follow-up jobs
# ---------------------------------------------------------------------------
def _dispatch_followup_tasks(jobs):
    """Send Celery tasks for each follow-up job."""
    from app.worker import send_followup
    from datetime import datetime

    for job in jobs:
        eta_seconds = (job.scheduled_at - datetime.utcnow()).total_seconds()
        if eta_seconds < 0:
            eta_seconds = 0

        result = send_followup.apply_async(
            args=[job.id],
            countdown=eta_seconds,
        )

        # Store the Celery task ID for potential cancellation
        from app.database import SessionLocal
        db = SessionLocal()
        try:
            job.celery_task_id = result.id
            db.merge(job)
            db.commit()
        finally:
            db.close()
