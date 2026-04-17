import json
from datetime import datetime
from typing import List

from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Enum as SAEnum
)
from sqlalchemy.orm import relationship

from app.database import Base


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------
class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    business_name = Column(String(255), nullable=False)
    twilio_number = Column(String(20), nullable=False, unique=True)
    forward_to_number = Column(String(20), nullable=False)
    booking_link = Column(String(500), nullable=True, default="")
    ai_prompt = Column(Text, nullable=False)
    # JSON string: e.g. [10, 1440, 2880] (minutes)
    followup_cadence = Column(Text, nullable=False, default="[10, 1440, 2880]")
    created_at = Column(DateTime, default=datetime.utcnow)

    leads = relationship("Lead", back_populates="client", cascade="all, delete-orphan")

    @property
    def cadence_minutes(self) -> List[int]:
        return json.loads(self.followup_cadence)


# ---------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------
class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False, index=True)
    phone = Column(String(20), nullable=False)
    status = Column(
        SAEnum("new", "engaged", "booked", "opted_out", name="lead_status"),
        default="new",
        nullable=False,
    )
    created_at = Column(DateTime, default=datetime.utcnow)

    client = relationship("Client", back_populates="leads")
    messages = relationship("Message", back_populates="lead", cascade="all, delete-orphan")
    followup_jobs = relationship("FollowupJob", back_populates="lead", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=False, index=True)
    direction = Column(
        SAEnum("inbound", "outbound", name="msg_direction"),
        nullable=False,
    )
    body = Column(Text, nullable=False)
    sent_at = Column(DateTime, default=datetime.utcnow)

    lead = relationship("Lead", back_populates="messages")


# ---------------------------------------------------------------------------
# Follow-up Jobs
# ---------------------------------------------------------------------------
class FollowupJob(Base):
    __tablename__ = "followup_jobs"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=False, index=True)
    scheduled_at = Column(DateTime, nullable=False)
    followup_type = Column(String(50), nullable=False)  # e.g. "10min", "24hr", "48hr"
    status = Column(
        SAEnum("pending", "sent", "cancelled", name="followup_status"),
        default="pending",
        nullable=False,
    )
    celery_task_id = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    lead = relationship("Lead", back_populates="followup_jobs")
