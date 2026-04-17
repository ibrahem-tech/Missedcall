import logging
from typing import Optional

from twilio.rest import Client as TwilioClient
from twilio.request_validator import RequestValidator

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_twilio_client: Optional[TwilioClient] = None
_validator: Optional[RequestValidator] = None


def _get_client() -> TwilioClient:
    global _twilio_client
    if _twilio_client is None:
        _twilio_client = TwilioClient(
            settings.twilio_account_sid, settings.twilio_auth_token
        )
    return _twilio_client


def _get_validator() -> RequestValidator:
    global _validator
    if _validator is None:
        _validator = RequestValidator(settings.twilio_auth_token)
    return _validator


def send_sms(to: str, from_: str, body: str) -> str:
    """Send an SMS via Twilio. Returns the message SID."""
    client = _get_client()
    message = client.messages.create(to=to, from_=from_, body=body)
    logger.info(f"SMS sent to {to} | SID: {message.sid}")
    return message.sid


def validate_twilio_signature(url: str, params: dict, signature: str) -> bool:
    """Validate that a webhook request actually came from Twilio."""
    validator = _get_validator()
    return validator.validate(url, params, signature)
