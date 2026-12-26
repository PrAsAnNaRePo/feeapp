"""Email sending. `console` (default) logs emails; `zeptomail` sends through Zoho ZeptoMail.

ZeptoMail needs a verified sending domain (its SPF and DKIM records added to the domain's
DNS) and a "Send Mail" token from the ZeptoMail dashboard.
"""

import logging
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

import httpx

from app.core.config import settings

log = logging.getLogger("feeapp.email")


class EmailError(Exception):
    pass


class Mailer(Protocol):
    async def send(self, to: str, subject: str, text: str) -> None:
        """Raises EmailError."""
        ...


@dataclass
class ConsoleMailer:
    """Logs instead of sending. `sent` lets tests and local dev see what went out."""

    sent: list[tuple[str, str, str]] = field(default_factory=list)

    async def send(self, to: str, subject: str, text: str) -> None:
        self.sent.append((to, subject, text))
        log.info("Email to %s: %s\n%s", to, subject, text)


class ZeptoMailer:
    def __init__(self, url: str, token: str, from_address: str, from_name: str):
        self._url = url
        self._headers = {"Authorization": f"Zoho-enczapikey {token}"}
        self._from = {"address": from_address, "name": from_name}

    async def send(self, to: str, subject: str, text: str) -> None:
        payload = {
            "from": self._from,
            "to": [{"email_address": {"address": to}}],
            "subject": subject,
            "textbody": text,
        }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(self._url, json=payload, headers=self._headers)
        except httpx.HTTPError as exc:
            raise EmailError(f"network error: {exc}") from exc
        if r.status_code >= 400:
            raise EmailError(f"ZeptoMail {r.status_code}: {r.text[:300]}")


@lru_cache
def get_mailer() -> Mailer:
    if settings.email_provider == "zeptomail":
        return ZeptoMailer(
            settings.zeptomail_url,
            settings.zeptomail_token,
            settings.email_from_address,
            settings.email_from_name,
        )
    return ConsoleMailer()
