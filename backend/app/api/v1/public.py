"""Endpoints parents hit without logging in, plus gateway webhooks.

Access is by unguessable token only; responses reveal nothing beyond that one due.
"""

import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.v1.invoices import pdf_response
from app.core.config import settings
from app.core.deps import SessionDep
from app.integrations.payments import FakeGateway, get_gateway
from app.models import Branch, Due, GatewayOrder, Invoice, Organization, Payment, PayToken
from app.models.enums import DueStatus
from app.services.common import not_found
from app.services.messaging import invoice_url, send_receipt
from app.services.online import handle_cashfree_webhook, online_ready, start_checkout, sync_order

log = logging.getLogger("feeapp.public")

router = APIRouter(tags=["public"])


class ReceiptLink(BaseModel):
    number: str
    url: str


class PublicDue(BaseModel):
    center_name: str
    branch_name: str
    payer_name: str
    title: str
    amount_paise: int
    paid_paise: int
    outstanding_paise: int
    due_date: date
    status: DueStatus
    can_pay_online: bool
    receipts: list[ReceiptLink]


class CheckoutOut(BaseModel):
    order_id: str
    payment_session_id: str
    gateway: str  # "cashfree" -> use Cashfree JS SDK; "fake" -> call the dev endpoint
    environment: str  # "sandbox" | "production" (Cashfree SDK mode)
    amount_paise: int


async def _due_for_token(session: SessionDep, token: str) -> tuple[Due, PayToken]:
    pay_token = await session.scalar(select(PayToken).where(PayToken.token == token))
    if pay_token is None:
        raise not_found("payment link")
    due = await session.scalar(
        select(Due)
        .where(Due.id == pay_token.due_id)
        .options(selectinload(Due.member), selectinload(Due.payments).selectinload(Payment.invoice))
        .execution_options(populate_existing=True)
    )
    assert due is not None
    return due, pay_token


async def _public_view(session: SessionDep, token: str) -> PublicDue:
    due, _ = await _due_for_token(session, token)
    branch = await session.get(Branch, due.branch_id)
    org = await session.get(Organization, due.org_id)
    assert branch is not None and org is not None
    return PublicDue(
        center_name=org.name,
        branch_name=branch.name,
        payer_name=due.member.name if due.member else (due.payer_name or ""),
        title=due.title,
        amount_paise=due.amount_paise,
        paid_paise=due.paid_paise,
        outstanding_paise=due.outstanding_paise,
        due_date=due.due_date,
        status=due.status,
        can_pay_online=due.status in (DueStatus.PENDING, DueStatus.PARTIAL)
        and online_ready(branch),
        receipts=[
            ReceiptLink(number=p.invoice.number, url=invoice_url(p.invoice.public_token))
            for p in due.payments
            if p.invoice
        ],
    )


@router.get("/public/pay/{token}", response_model=PublicDue)
async def view_payment_link(token: str, session: SessionDep) -> PublicDue:
    return await _public_view(session, token)


@router.post("/public/pay/{token}/checkout", response_model=CheckoutOut)
async def checkout(token: str, session: SessionDep) -> CheckoutOut:
    """Start paying the outstanding amount. The frontend opens Cashfree checkout with
    payment_session_id; Cashfree then returns the parent to /pay/{token}/done."""
    due, _ = await _due_for_token(session, token)
    order = await start_checkout(session, due, token)
    await session.commit()
    gateway = get_gateway()
    return CheckoutOut(
        order_id=order.order_id,
        payment_session_id=order.payment_session_id,
        gateway=gateway.name,
        environment=gateway.environment,
        amount_paise=order.amount_paise,
    )


@router.get("/public/pay/{token}/status", response_model=PublicDue)
async def payment_status(token: str, order_id: str, session: SessionDep) -> PublicDue:
    """Called by the "done" page: checks the order with the gateway right away, so
    the parent sees "paid" even before the webhook arrives."""
    due, _ = await _due_for_token(session, token)
    order = await session.scalar(
        select(GatewayOrder).where(GatewayOrder.order_id == order_id, GatewayOrder.due_id == due.id)
    )
    if order is None:
        raise not_found("order")
    recorded = await sync_order(session, order)
    await session.commit()
    for paid_due_payment, invoice in recorded:
        await _send_receipt(session, paid_due_payment.due_id, invoice)
    return await _public_view(session, token)


async def _send_receipt(session: SessionDep, due_id, invoice: Invoice) -> None:
    due = await session.scalar(
        select(Due).where(Due.id == due_id).options(selectinload(Due.member))
    )
    if due is not None:
        await send_receipt(session, due, invoice)
        await session.commit()


@router.get("/public/invoices/{token}.pdf", response_class=Response)
async def public_invoice(token: str, session: SessionDep) -> Response:
    inv = await session.scalar(select(Invoice).where(Invoice.public_token == token))
    if inv is None:
        raise not_found("invoice")
    return pdf_response(inv)


@router.post("/webhooks/cashfree", status_code=status.HTTP_200_OK)
async def cashfree_webhook(request: Request, session: SessionDep) -> dict:
    raw = await request.body()
    try:
        recorded = await handle_cashfree_webhook(
            session,
            raw,
            request.headers.get("x-webhook-timestamp", ""),
            request.headers.get("x-webhook-signature", ""),
        )
    except PermissionError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid signature") from None
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid payload") from None
    await session.commit()
    for payment, invoice in recorded:
        await _send_receipt(session, payment.due_id, invoice)
    return {"ok": True}


# ---- local development only ----------------------------------------------------


@router.post("/dev/fake-gateway/orders/{order_id}/pay", include_in_schema=False)
async def fake_pay(order_id: str, session: SessionDep) -> dict:
    """Simulate the parent completing checkout (fake gateway, non-production only)."""
    gateway = get_gateway()
    if settings.environment == "production" or not isinstance(gateway, FakeGateway):
        raise not_found("page")
    order = await session.scalar(select(GatewayOrder).where(GatewayOrder.order_id == order_id))
    if order is None or order_id not in gateway.orders:
        raise not_found("order")
    payment = gateway.mark_paid(order_id)
    return {"payment_id": payment.payment_id, "status": payment.status}
