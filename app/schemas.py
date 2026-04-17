from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Client schemas
# ---------------------------------------------------------------------------
class ClientCreate(BaseModel):
    business_name: str
    twilio_number: str
    forward_to_number: str
    booking_link: str = ""  # Empty = no online booking, AI collects info via text
    ai_prompt: str
    followup_cadence: List[int] = [10, 1440, 2880]  # minutes


class ClientUpdate(BaseModel):
    business_name: Optional[str] = None
    forward_to_number: Optional[str] = None
    booking_link: Optional[str] = None
    ai_prompt: Optional[str] = None
    followup_cadence: Optional[List[int]] = None


class ClientOut(BaseModel):
    id: int
    business_name: str
    twilio_number: str
    forward_to_number: str
    booking_link: str = ""
    ai_prompt: str
    followup_cadence: List[int]
    created_at: datetime
    lead_count: int = 0

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Lead schemas
# ---------------------------------------------------------------------------
class LeadOut(BaseModel):
    id: int
    client_id: int
    phone: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Message schemas
# ---------------------------------------------------------------------------
class MessageOut(BaseModel):
    id: int
    lead_id: int
    direction: str
    body: str
    sent_at: datetime

    model_config = {"from_attributes": True}
