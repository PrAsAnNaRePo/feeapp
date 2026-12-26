"""WhatsApp sending. `console` (default) logs messages; `meta` uses the Cloud API.

Template names below must be created and approved in Meta Business Manager with the
same number of body parameters, in this order.
"""

import logging
import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx

from app.core.config import settings

log = logging.getLogger("feeapp.whatsapp")

# name -> body parameters, in order
TEMPLATES: dict[str, list[str]] = {
    "fee_payment_link": ["center", "payer_name", "title", "amount", "due_date", "pay_url"],
    "fee_reminder": ["center", "payer_name", "title", "outstanding", "due_date", "pay_url"],
    # Header: the invoice PDF as a document.
    "payment_receipt": ["center", "payer_name", "amount", "title", "invoice_number"],
}


@dataclass
class Message:
    template: str
    params: list[str]
    document_url: str | None = None
    document_filename: str | None = None

    def __post_init__(self) -> None:
        expected = TEMPLATES[self.template]
        if len(self.params) != len(expected):
            raise ValueError(f"{self.template} needs {len(expected)} params: {expected}")


class WhatsAppError(Exception):
    pass


class WhatsAppSender(Protocol):
    async def send(self, to_e164: str, message: Message) -> str:
        """Send and return the provider's message id. Raises WhatsAppError."""
        ...


@dataclass
class ConsoleSender:
    """Logs instead of sending. `sent` lets tests and local dev see what went out."""

    sent: list[tuple[str, Message]] = field(default_factory=list)

    async def send(self, to_e164: str, message: Message) -> str:
        self.sent.append((to_e164, message))
        log.info("WhatsApp to %s: %s %s", to_e164, message.template, message.params)
        return f"console-{uuid.uuid4().hex[:12]}"


class MetaCloudSender:
    def __init__(self, token: str, phone_number_id: str, api_version: str, language: str):
        self._url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
        self._headers = {"Authorization": f"Bearer {token}"}
        self._language = language

    async def send(self, to_e164: str, message: Message) -> str:
        components: list[dict] = []
        if message.document_url:
            components.append(
                {
                    "type": "header",
                    "parameters": [
                        {
                            "type": "document",
                            "document": {
                                "link": message.document_url,
                                "filename": message.document_filename or "document.pdf",
                            },
                        }
                    ],
                }
            )
        components.append(
            {"type": "body", "parameters": [{"type": "text", "text": p} for p in message.params]}
        )
        payload = {
            "messaging_product": "whatsapp",
            "to": to_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": message.template,
                "language": {"code": self._language},
                "components": components,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(self._url, json=payload, headers=self._headers)
        except httpx.HTTPError as exc:
            raise WhatsAppError(f"network error: {exc}") from exc
        if r.status_code >= 400:
            raise WhatsAppError(f"Meta API {r.status_code}: {r.text[:300]}")
        return r.json()["messages"][0]["id"]


@lru_cache
def get_sender() -> WhatsAppSender:
    if settings.whatsapp_provider == "meta":
        return MetaCloudSender(
            settings.whatsapp_token,
            settings.whatsapp_phone_number_id,
            settings.whatsapp_api_version,
            settings.whatsapp_template_language,
        )
    return ConsoleSender()
