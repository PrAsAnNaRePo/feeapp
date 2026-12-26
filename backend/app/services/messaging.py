"""WhatsApp messages about dues: payment links, reminders and receipts.

Automatic jobs (links shortly before due, rule-based reminders) live here too; the
worker calls them on a schedule.
"""

import logging
import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.integrations.whatsapp import Message, WhatsAppError, get_sender
from app.models import (
    Branch,
    Due,
    Enrollment,
    Group,
    Invoice,
    NotificationLog,
    Organization,
    PayToken,
    ReminderRule,
)
from app.models.enums import (
    DueStatus,
    NotificationKind,
    NotificationStatus,
)
from app.services.common import IST, not_suspended, utc_now
from app.services.money import format_inr

log = logging.getLogger("feeapp.messaging")

UNPAID = (DueStatus.PENDING, DueStatus.PARTIAL)


def pay_url(token: str) -> str:
    return f"{settings.public_app_url.rstrip('/')}/pay/{token}"


def invoice_url(token: str) -> str:
    return f"{settings.public_api_url.rstrip('/')}/api/v1/public/invoices/{token}.pdf"


async def ensure_pay_token(session: AsyncSession, due: Due) -> PayToken:
    token = await session.scalar(select(PayToken).where(PayToken.due_id == due.id))
    if token is None:
        token = PayToken(org_id=due.org_id, due_id=due.id, token=secrets.token_urlsafe(16))
        session.add(token)
        await session.flush()
    return token


def recipient(due: Due) -> str | None:
    """Messages go to the guardian when we have one. Requires due.member loaded."""
    if due.member is not None:
        if not due.member.wa_opt_in or due.member.archived_at:
            return None
        return due.member.guardian_phone or due.member.phone
    return due.payer_phone


def _payer_name(due: Due) -> str:
    return due.member.name if due.member else (due.payer_name or "")


def in_message_window(now: datetime) -> bool:
    hour = now.astimezone(IST).hour
    return settings.message_window_start_hour <= hour < settings.message_window_end_hour


async def _deliver(
    session: AsyncSession,
    due: Due,
    kind: NotificationKind,
    message_for: Callable[[str], Awaitable[Message]],
    *,
    rule_id: uuid.UUID | None = None,
) -> NotificationLog | None:
    """Log-then-send. For rule reminders the log row is the claim (unique per due+rule),
    so two workers can't send the same reminder twice. Returns None if already claimed."""
    org = await session.get(Organization, due.org_id)
    assert org is not None
    to = recipient(due)
    message: Message = await message_for(org.name)
    entry = NotificationLog(
        org_id=due.org_id,
        due_id=due.id,
        rule_id=rule_id,
        kind=kind,
        to_phone=to,
        template=message.template,
        status=NotificationStatus.SKIPPED if to is None else NotificationStatus.FAILED,
        error="no WhatsApp consent or phone" if to is None else None,
    )
    try:
        async with session.begin_nested():
            session.add(entry)
    except IntegrityError:
        return None
    if to is None:
        return entry
    try:
        entry.provider_message_id = await get_sender().send(to, message)
        entry.status = NotificationStatus.SENT
        entry.error = None
    except WhatsAppError as exc:
        entry.error = str(exc)[:500]
        log.warning("WhatsApp send failed for due %s: %s", due.id, exc)
    return entry


async def send_payment_link(session: AsyncSession, due: Due) -> NotificationLog | None:
    async def build(center: str) -> Message:
        token = await ensure_pay_token(session, due)
        return Message(
            "fee_payment_link",
            [
                center,
                _payer_name(due),
                due.title,
                format_inr(due.amount_paise - due.paid_paise),
                due.due_date.strftime("%d %b %Y"),
                pay_url(token.token),
            ],
        )

    entry = await _deliver(session, due, NotificationKind.PAYMENT_LINK, build)
    if entry is not None and entry.status == NotificationStatus.SENT:
        due.link_sent_at = utc_now()
    return entry


async def send_reminder(
    session: AsyncSession, due: Due, rule_id: uuid.UUID | None = None
) -> NotificationLog | None:
    async def build(center: str) -> Message:
        token = await ensure_pay_token(session, due)
        return Message(
            "fee_reminder",
            [
                center,
                _payer_name(due),
                due.title,
                format_inr(due.amount_paise - due.paid_paise),
                due.due_date.strftime("%d %b %Y"),
                pay_url(token.token),
            ],
        )

    entry = await _deliver(session, due, NotificationKind.REMINDER, build, rule_id=rule_id)
    if entry is not None and entry.status == NotificationStatus.SENT:
        due.last_reminded_at = utc_now()
    return entry


async def send_receipt(session: AsyncSession, due: Due, invoice: Invoice) -> NotificationLog | None:
    async def build(center: str) -> Message:
        return Message(
            "payment_receipt",
            [center, _payer_name(due), format_inr(invoice.total_paise), due.title, invoice.number],
            document_url=invoice_url(invoice.public_token),
            document_filename=f"{invoice.number.replace('/', '-')}.pdf",
        )

    return await _deliver(session, due, NotificationKind.RECEIPT, build)


# ---- scheduled jobs ----------------------------------------------------------------


# Fees of a member frozen in their group get no automatic messages (manual ones still work).
_NOT_FROZEN = or_(Due.enrollment_id.is_(None), Enrollment.active.is_(True))


async def send_due_links(session: AsyncSession, now: datetime, limit: int = 500) -> int:
    """Send links for unpaid dues falling due within `link_lead_days`, once each."""
    if not in_message_window(now):
        return 0
    today = now.astimezone(IST).date()
    dues = (
        await session.scalars(
            select(Due)
            .join(Branch, Branch.id == Due.branch_id)
            .outerjoin(Enrollment, Enrollment.id == Due.enrollment_id)
            .where(
                Due.status.in_(UNPAID),
                _NOT_FROZEN,
                Due.link_sent_at.is_(None),
                Due.due_date <= today + timedelta(days=settings.link_lead_days),
                Branch.auto_send_links.is_(True),
                not_suspended(Due.org_id),
            )
            .options(selectinload(Due.member))
            .order_by(Due.due_date)
            .limit(limit)
        )
    ).all()
    sent = 0
    for due in dues:
        entry = await send_payment_link(session, due)
        if entry and entry.status == NotificationStatus.SENT:
            sent += 1
        elif entry and entry.status == NotificationStatus.SKIPPED:
            due.link_sent_at = utc_now()  # don't retry every hour for no-consent payers
    return sent


async def send_rule_reminders(session: AsyncSession, now: datetime) -> int:
    """On a group's reminder day, send a reminder (with the payment link) for each of its
    unpaid fees due that month: once per fee per reminder day. Yesterday's reminder days
    run too, in case that run was missed."""
    if not in_message_window(now):
        return 0
    today = now.astimezone(IST).date()
    on_day = {d.day: d for d in (today - timedelta(days=1), today)}
    rules = (
        await session.scalars(
            select(ReminderRule)
            .join(Group, Group.id == ReminderRule.group_id)
            .where(
                ReminderRule.day.in_(on_day),
                Group.inactive_since.is_(None),
                not_suspended(Group.org_id),
            )
        )
    ).all()
    if not rules:
        return 0
    already = set(
        (
            await session.execute(
                select(NotificationLog.due_id, NotificationLog.rule_id).where(
                    NotificationLog.rule_id.in_([r.id for r in rules])
                )
            )
        ).all()
    )
    sent = 0
    reminded: set[uuid.UUID] = set()  # at most one reminder per fee per run
    for rule in rules:
        day = on_day[rule.day]
        month_end = (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        dues = (
            await session.scalars(
                select(Due)
                .outerjoin(Enrollment, Enrollment.id == Due.enrollment_id)
                .where(
                    Due.group_id == rule.group_id,
                    Due.status.in_(UNPAID),
                    _NOT_FROZEN,
                    Due.due_date.between(day.replace(day=1), month_end),
                )
                .options(selectinload(Due.member))
            )
        ).all()
        for due in dues:
            if due.id in reminded or (due.id, rule.id) in already:
                continue
            reminded.add(due.id)
            entry = await send_reminder(session, due, rule.id)
            if entry and entry.status == NotificationStatus.SENT:
                sent += 1
    return sent
