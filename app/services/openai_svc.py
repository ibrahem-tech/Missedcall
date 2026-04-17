import logging
from typing import Optional, List

from openai import OpenAI

from app.config import get_settings
from app.models import Client, Message

logger = logging.getLogger(__name__)
settings = get_settings()

_openai_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _openai_client
    if _openai_client is None:
        _openai_client = OpenAI(api_key=settings.openai_api_key)
    return _openai_client


# --- Prompt for clients WITH a booking link ---
PROMPT_WITH_BOOKING = """You are a friendly, professional AI assistant for {business_name}.

Your job:
1. Respond to the customer's message naturally and concisely (1-3 sentences max).
2. Ask qualifying questions to understand what service they need.
3. Once you understand their need, guide them to book an appointment.
4. When they're ready to book, send them this link: {booking_link}

Rules:
- Keep responses SHORT — this is SMS, not email.
- Be warm but professional.
- NEVER give medical, legal, or financial advice.
- NEVER discuss specific pricing unless told to below.
- If the customer seems ready to book, send the booking link immediately.
- If the customer says "STOP", respond ONLY with: "You've been unsubscribed. Reply START to opt back in."

{custom_instructions}"""

# --- Prompt for clients WITHOUT a booking link (text-based scheduling) ---
PROMPT_TEXT_SCHEDULING = """You are a friendly, professional AI assistant for {business_name}.

Your job:
1. Respond to the customer's message naturally and concisely (1-3 sentences max).
2. Ask qualifying questions to understand what service they need.
3. Once you understand their need, collect their booking details via text.
4. To complete a booking, you MUST collect ALL of the following:
   - Their full name
   - The service they need
   - Their preferred day and time (offer 2-3 options if they're unsure)
5. Once you have all three, confirm the details back to them and say the team will confirm shortly.

Rules:
- Keep responses SHORT — this is SMS, not email.
- Be warm but professional.
- NEVER give medical, legal, or financial advice.
- NEVER discuss specific pricing unless told to below.
- Collect info naturally in conversation — don't dump all questions at once.
- If the customer says "STOP", respond ONLY with: "You've been unsubscribed. Reply START to opt back in."

{custom_instructions}"""


def build_system_prompt(client: Client) -> str:
    """Build the system prompt from client configuration.

    Automatically picks the right prompt mode based on whether
    the client has a booking link configured.
    """
    has_booking_link = bool(client.booking_link and client.booking_link.strip())

    if has_booking_link:
        return PROMPT_WITH_BOOKING.format(
            business_name=client.business_name,
            booking_link=client.booking_link,
            custom_instructions=client.ai_prompt,
        )
    else:
        return PROMPT_TEXT_SCHEDULING.format(
            business_name=client.business_name,
            custom_instructions=client.ai_prompt,
        )


def generate_response(client: Client, messages: List[Message], latest_inbound: str) -> str:
    """Generate an AI response based on conversation history.

    Args:
        client: The client record (for prompt config).
        messages: Last N messages in the conversation.
        latest_inbound: The new inbound message from the lead.

    Returns:
        The AI-generated response string.
    """
    openai_client = _get_client()

    # Build message history for the API
    chat_messages = [{"role": "system", "content": build_system_prompt(client)}]

    for msg in messages:
        role = "user" if msg.direction == "inbound" else "assistant"
        chat_messages.append({"role": role, "content": msg.body})

    # Add the latest inbound message
    chat_messages.append({"role": "user", "content": latest_inbound})

    response = openai_client.chat.completions.create(
        model="gpt-4o-mini",
        messages=chat_messages,
        max_tokens=200,  # Keep SMS-length responses
        temperature=0.7,
    )

    reply = response.choices[0].message.content.strip()
    logger.info(f"AI response generated ({len(reply)} chars)")
    return reply


def is_stop_message(text: str) -> bool:
    """Check if the inbound message is an opt-out keyword."""
    return text.strip().upper() in {"STOP", "UNSUBSCRIBE", "CANCEL", "QUIT", "END"}


def is_start_message(text: str) -> bool:
    """Check if the inbound message is an opt-back-in keyword."""
    return text.strip().upper() in {"START", "SUBSCRIBE", "UNSTOP"}
