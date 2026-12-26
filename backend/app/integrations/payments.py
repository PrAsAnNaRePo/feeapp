"""Payment gateway. `fake` (default) needs no credentials; `cashfree` uses the
Cashfree Embedded Payments partner APIs.

shortcut: the Cashfree client follows the public docs (orders, order payments,
webhook signature) but has not been run against the sandbox yet. Verify with
sandbox partner keys before going live.
"""

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Protocol

import httpx

from app.core.config import settings


@dataclass
class Customer:
    id: str
    name: str
    phone_e164: str


@dataclass
class CreatedOrder:
    payment_session_id: str


@dataclass
class GatewayPayment:
    payment_id: str
    status: str  # SUCCESS, FAILED, PENDING, USER_DROPPED, ...
    amount_paise: int
    paid_at: datetime | None


class GatewayError(Exception):
    pass


class PaymentGateway(Protocol):
    name: str
    environment: str

    async def create_order(
        self,
        *,
        merchant_id: str | None,
        order_id: str,
        amount_paise: int,
        customer: Customer,
        return_url: str,
        notify_url: str,
    ) -> CreatedOrder: ...

    async def get_order_payments(
        self, *, merchant_id: str | None, order_id: str
    ) -> list[GatewayPayment]: ...

    def verify_webhook(self, raw_body: bytes, timestamp: str, signature: str) -> bool: ...


def _sign(secret: str, timestamp: str, raw_body: bytes) -> str:
    # Cashfree: Base64(HMAC-SHA256(timestamp + rawBody)), no separator.
    mac = hmac.new(secret.encode(), timestamp.encode() + raw_body, hashlib.sha256)
    return base64.b64encode(mac.digest()).decode()


def _to_paise(amount: float | int | str) -> int:
    return int((Decimal(str(amount)) * 100).quantize(Decimal(1)))


@dataclass
class FakeGateway:
    """In-memory stand-in for local development and tests.

    Mark an order paid with `mark_paid` (exposed at /dev/fake-gateway/... outside
    production) to simulate the parent completing checkout.
    """

    name: str = "fake"
    environment: str = "sandbox"
    webhook_secret: str = "fake-webhook-secret"
    orders: dict[str, dict] = field(default_factory=dict)

    async def create_order(
        self, *, merchant_id, order_id, amount_paise, customer, return_url, notify_url
    ):
        self.orders[order_id] = {
            "amount_paise": amount_paise,
            "payments": [],
            "merchant_id": merchant_id,
        }
        return CreatedOrder(payment_session_id=f"fake_session_{secrets.token_hex(8)}")

    async def get_order_payments(self, *, merchant_id, order_id):
        order = self.orders.get(order_id)
        if order is None:
            raise GatewayError(f"unknown order {order_id}")
        return list(order["payments"])

    def mark_paid(self, order_id: str, amount_paise: int | None = None) -> GatewayPayment:
        order = self.orders[order_id]
        payment = GatewayPayment(
            payment_id=f"fakepay_{secrets.token_hex(6)}",
            status="SUCCESS",
            amount_paise=amount_paise or order["amount_paise"],
            paid_at=datetime.now().astimezone(),
        )
        order["payments"].append(payment)
        return payment

    def sign(self, timestamp: str, raw_body: bytes) -> str:
        return _sign(self.webhook_secret, timestamp, raw_body)

    def verify_webhook(self, raw_body: bytes, timestamp: str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(timestamp, raw_body), signature)


class CashfreeGateway:
    name = "cashfree"

    def __init__(self, partner_api_key: str, environment: str, api_version: str):
        self.environment = environment
        self._key = partner_api_key
        self._base = (
            "https://api.cashfree.com/pg"
            if environment == "production"
            else "https://sandbox.cashfree.com/pg"
        )
        self._version = api_version

    def _headers(self, merchant_id: str | None) -> dict[str, str]:
        if not merchant_id:
            raise GatewayError("this branch has no Cashfree merchant account yet")
        return {
            "x-api-version": self._version,
            "x-partner-apikey": self._key,
            "x-partner-merchantid": merchant_id,
            "content-type": "application/json",
        }

    async def _request(self, method: str, path: str, merchant_id: str | None, **kw) -> dict | list:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.request(
                    method, f"{self._base}{path}", headers=self._headers(merchant_id), **kw
                )
        except httpx.HTTPError as exc:
            raise GatewayError(f"network error: {exc}") from exc
        if r.status_code >= 400:
            raise GatewayError(f"Cashfree {r.status_code}: {r.text[:300]}")
        return r.json()

    async def create_order(
        self, *, merchant_id, order_id, amount_paise, customer, return_url, notify_url
    ):
        body = {
            "order_id": order_id,
            "order_amount": float(Decimal(amount_paise) / 100),
            "order_currency": "INR",
            "customer_details": {
                "customer_id": customer.id,
                "customer_name": customer.name[:100],
                "customer_phone": customer.phone_e164.removeprefix("+91"),
            },
            "order_meta": {"return_url": return_url, "notify_url": notify_url},
        }
        data = await self._request("POST", "/orders", merchant_id, json=body)
        assert isinstance(data, dict)
        return CreatedOrder(payment_session_id=data["payment_session_id"])

    async def get_order_payments(self, *, merchant_id, order_id):
        data = await self._request("GET", f"/orders/{order_id}/payments", merchant_id)
        assert isinstance(data, list)
        return [
            GatewayPayment(
                payment_id=str(p["cf_payment_id"]),
                status=p["payment_status"],
                amount_paise=_to_paise(p["payment_amount"]),
                paid_at=datetime.fromisoformat(p["payment_time"])
                if p.get("payment_time")
                else None,
            )
            for p in data
        ]

    def verify_webhook(self, raw_body: bytes, timestamp: str, signature: str) -> bool:
        # Partner webhooks are signed with the partner API key.
        return hmac.compare_digest(_sign(self._key, timestamp, raw_body), signature)


@lru_cache
def get_gateway() -> PaymentGateway:
    if settings.payment_gateway == "cashfree":
        return CashfreeGateway(
            settings.cashfree_partner_api_key, settings.cashfree_env, settings.cashfree_api_version
        )
    return FakeGateway()
