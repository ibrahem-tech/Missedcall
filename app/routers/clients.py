import json
import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Client, Lead, Message
from app.schemas import ClientCreate, ClientUpdate, ClientOut, LeadOut, MessageOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/clients", tags=["clients"])


# ---------------------------------------------------------------------------
# POST /api/clients — Create a new client
# ---------------------------------------------------------------------------
@router.post("/", response_model=ClientOut)
def create_client(payload: ClientCreate, db: Session = Depends(get_db)):
    # Check for duplicate Twilio number
    existing = db.query(Client).filter(Client.twilio_number == payload.twilio_number).first()
    if existing:
        raise HTTPException(status_code=400, detail="Twilio number already registered")

    client = Client(
        business_name=payload.business_name,
        twilio_number=payload.twilio_number,
        forward_to_number=payload.forward_to_number,
        booking_link=payload.booking_link,
        ai_prompt=payload.ai_prompt,
        followup_cadence=json.dumps(payload.followup_cadence),
    )
    db.add(client)
    db.commit()
    db.refresh(client)

    return _client_to_out(client, db)


# ---------------------------------------------------------------------------
# GET /api/clients — List all clients
# ---------------------------------------------------------------------------
@router.get("/", response_model=List[ClientOut])
def list_clients(db: Session = Depends(get_db)):
    clients = db.query(Client).order_by(Client.created_at.desc()).all()
    return [_client_to_out(c, db) for c in clients]


# ---------------------------------------------------------------------------
# GET /api/clients/{id} — Get a single client
# ---------------------------------------------------------------------------
@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: int, db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return _client_to_out(client, db)


# ---------------------------------------------------------------------------
# PUT /api/clients/{id} — Update client config
# ---------------------------------------------------------------------------
@router.put("/{client_id}", response_model=ClientOut)
def update_client(client_id: int, payload: ClientUpdate, db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    if payload.business_name is not None:
        client.business_name = payload.business_name
    if payload.forward_to_number is not None:
        client.forward_to_number = payload.forward_to_number
    if payload.booking_link is not None:
        client.booking_link = payload.booking_link
    if payload.ai_prompt is not None:
        client.ai_prompt = payload.ai_prompt
    if payload.followup_cadence is not None:
        client.followup_cadence = json.dumps(payload.followup_cadence)

    db.commit()
    db.refresh(client)
    return _client_to_out(client, db)


# ---------------------------------------------------------------------------
# GET /api/clients/{id}/leads — List leads for a client
# ---------------------------------------------------------------------------
@router.get("/{client_id}/leads", response_model=List[LeadOut])
def list_leads(client_id: int, db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    leads = (
        db.query(Lead)
        .filter(Lead.client_id == client_id)
        .order_by(Lead.created_at.desc())
        .all()
    )
    return leads


# ---------------------------------------------------------------------------
# GET /api/leads/{id}/messages — Conversation history for a lead
# ---------------------------------------------------------------------------
@router.get("/leads/{lead_id}/messages", response_model=List[MessageOut])
def get_lead_messages(lead_id: int, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    messages = (
        db.query(Message)
        .filter(Message.lead_id == lead_id)
        .order_by(Message.sent_at.asc())
        .all()
    )
    return messages


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
def _client_to_out(client: Client, db: Session) -> ClientOut:
    """Convert a Client ORM object to the output schema with lead count."""
    lead_count = db.query(Lead).filter(Lead.client_id == client.id).count()
    return ClientOut(
        id=client.id,
        business_name=client.business_name,
        twilio_number=client.twilio_number,
        forward_to_number=client.forward_to_number,
        booking_link=client.booking_link,
        ai_prompt=client.ai_prompt,
        followup_cadence=client.cadence_minutes,
        created_at=client.created_at,
        lead_count=lead_count,
    )
