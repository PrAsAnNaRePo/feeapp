"""Online payments: checkout from the pay page, applying gateway payments, webhooks."""

import json
import logging
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.integrations.payments import Customer, GatewayError, get_gateway
from app.models import Branch, Due, GatewayOrder, Invoice, Payment, WebhookEvent
from app.models.enums import DueStatus, OrderStatus, PaymentMode
from app.services.common import IST, unprocessable, utc_now
from app.services.messaging import pay_url
from app.services.payments import record_payment

log = logging.getLogger("feeapp.online")

ORDER_REUSE_WINDOW = timedelta(minutes=30)


def online_ready(branch: Branch) -> bool:
    return settings.payment_gateway == "fake" or bool(branch.cf_merchant_id)


async def start_checkout(session: AsyncSession, due: Due, token: str) -> GatewayOrder:
    """Create (or reuse) a gateway order for what's still owed. Caller commits."""
    if due.status not in (DueStatus.PENDING, DueStatus.PARTIAL):
        raise unprocessable("nothing to pay on this link")
    branch = await session.get(Branch, due.branch_id)
    assert branch is not None
    if not online_ready(branch):
        raise unprocessable("online payments aren't set up for this center yet")
    outstanding = due.amount_paise - due.paid_paise

    recent = await session.scalar(
        select(GatewayOrder)
        .where(
            GatewayOrder.due_id == due.id,
            GatewayOrder.status == OrderStatus.ACTIVE,
            GatewayOrder.amount_paise == outstanding,
            GatewayOrder.created_at >= utc_now() - ORDER_REUSE_WINDOW,
        )
        .order_by(GatewayOrder.created_at.desc())
    )
    if recent is not None:
        return recent

    gateway = get_gateway()
    order_id = f"fa_{due.id.hex[:16]}_{secrets.token_hex(4)}"
    payer_phone = due.member.phone if due.member else due.payer_phone
    payer_name = due.member.name if due.member else due.payer_name
    try:
        created = await gateway.create_order(
            merchant_id=branch.cf_merchant_id,
            order_id=order_id,
            amount_paise=outstanding,
            customer=Customer(
                id=str(due.member_id or due.id),
                name=payer_name or "Payer",
                phone_e164=payer_phone or "",
            ),
            return_url=f"{pay_url(token)}/done?order_id={order_id}",
            notify_url=f"{settings.public_api_url.rstrip('/')}/api/v1/webhooks/cashfree",
        )
    except GatewayError as exc:
        log.error("create_order failed for due %s: %s", due.id, exc)
        raise unprocessable("couldn't start the payment, please try again") from exc
    order = GatewayOrder(
        org_id=due.org_id,
        due_id=due.id,
        order_id=order_id,
        merchant_id=branch.cf_merchant_id,
        payment_session_id=created.payment_session_id,
        amount_paise=outstanding,
    )
    session.add(order)
    await session.flush()
    return order


async def _lock_due(session: AsyncSession, due_id) -> Due:
    due = await session.scalar(
        select(Due)
        .where(Due.id == due_id)
        .options(selectinload(Due.member))
        .with_for_update(of=Due)
        .execution_options(populate_existing=True)
    )
    assert due is not None
    return due


async def apply_gateway_payment(
    session: AsyncSession,
    order: GatewayOrder,
    payment_id: str,
    amount_paise: int,
    paid_at: datetime | None,
) -> tuple[Payment, Invoice] | None:
    """Record one successful gateway payment exactly once. Caller commits.

    Returns None if it was already recorded (webhook + reconciliation both saw it),
    or if it couldn't be applied (order.error explains; needs a manual refund).
    """
    exists = await session.scalar(
        select(Payment.id).where(Payment.gateway_payment_id == payment_id)
    )
    if exists:
        return None
    due = await _lock_due(session, order.due_id)
    paid_on = (paid_at or utc_now()).astimezone(IST).date()
    try:
        async with session.begin_nested():
            result = await record_payment(
                session,
                due,
                amount_paise,
                PaymentMode.ONLINE,
                paid_on,
                gateway_payment_id=payment_id,
            )
    except IntegrityError:
        return None  # recorded concurrently
    except Exception as exc:  # e.g. due cancelled / already paid by cash: money needs refunding
        order.error = f"payment {payment_id} not applied: {getattr(exc, 'detail', exc)}"[:500]
        log.error("order %s: %s", order.order_id, order.error)
        order.status = OrderStatus.PAID
        return None
    order.status = OrderStatus.PAID
    return result


async def sync_order(session: AsyncSession, order: GatewayOrder) -> list[tuple[Payment, Invoice]]:
    """Ask the gateway what happened to an order and record any successful payment."""
    try:
        payments = await get_gateway().get_order_payments(
            merchant_id=order.merchant_id, order_id=order.order_id
        )
    except GatewayError as exc:
        log.warning("couldn't fetch order %s: %s", order.order_id, exc)
        return []
    recorded = []
    for p in payments:
        if p.status == "SUCCESS":
            result = await apply_gateway_payment(
                session, order, p.payment_id, p.amount_paise, p.paid_at
            )
            if result:
                recorded.append(result)
    return recorded


async def reconcile_orders(session: AsyncSession, now: datetime) -> int:
    """Catch payments whose webhook never arrived. Run every ~15 minutes."""
    orders = (
        await session.scalars(
            select(GatewayOrder).where(
                GatewayOrder.status == OrderStatus.ACTIVE,
                GatewayOrder.created_at <= now - timedelta(minutes=10),
                GatewayOrder.created_at >= now - timedelta(days=2),
            )
        )
    ).all()
    count = 0
    for order in orders:
        count += len(await sync_order(session, order))
        if order.status == OrderStatus.ACTIVE and order.created_at <= now - timedelta(days=1):
            order.status = OrderStatus.FAILED  # abandoned checkout
    return count


async def handle_cashfree_webhook(
    session: AsyncSession, raw_body: bytes, timestamp: str, signature: str
) -> list[tuple[Payment, Invoice]]:
    """Verify, deduplicate and apply. Caller commits. Raises PermissionError if unsigned."""
    if not get_gateway().verify_webhook(raw_body, timestamp, signature):
        raise PermissionError("bad signature")
    payload = json.loads(raw_body)
    event_type = str(payload.get("type", "unknown"))
    data = payload.get("data") or {}
    order_id = (data.get("order") or {}).get("order_id")
    payment = data.get("payment") or {}
    key = f"{event_type}:{payment.get('cf_payment_id') or order_id or timestamp}"

    event = WebhookEvent(
        provider="cashfree", event_key=key[:120], event_type=event_type[:60], payload=payload
    )
    try:
        async with session.begin_nested():
            session.add(event)
    except IntegrityError:
        return []  # duplicate delivery

    recorded: list[tuple[Payment, Invoice]] = []
    if event_type == "PAYMENT_SUCCESS_WEBHOOK" and order_id:
        order = await session.scalar(select(GatewayOrder).where(GatewayOrder.order_id == order_id))
        if order is None:
            event.error = "unknown order"
        else:
            # Ask the gateway rather than trusting payload amounts.
            recorded = await sync_order(session, order)
    event.processed_at = utc_now()
    return recorded
