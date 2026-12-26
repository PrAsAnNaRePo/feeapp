import csv
import io
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.deps import CurrentAdmin, SessionDep
from app.models import (
    Branch,
    Due,
    Enrollment,
    Group,
    Member,
    NotificationLog,
    Payment,
    PayToken,
)
from app.models.enums import DueSource, DueStatus, NotificationStatus, PaymentMode
from app.schemas.billing import (
    BillingRunOut,
    BulkRemindIn,
    BulkSendIn,
    BulkSendOut,
    DueDetail,
    DueFilter,
    DueOut,
    DueSort,
    InstantCollectIn,
    InvoiceRef,
    NotificationOut,
    OfflinePaymentIn,
    PayerRef,
    PaymentOut,
    Ref,
)
from app.schemas.common import Page
from app.services.billing import generate_dues
from app.services.common import IST, get_owned, not_found, today_ist, unprocessable, utc_now
from app.services.messaging import pay_url, send_payment_link, send_receipt, send_reminder
from app.services.payments import record_payment

router = APIRouter(tags=["dues"])

_UNPAID = (DueStatus.PENDING, DueStatus.PARTIAL)
_WITH_REFS = (selectinload(Due.member), selectinload(Due.group))


def as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite hands back naive datetimes


def due_out(due: Due, today: date, last_paid_on: date | None = None) -> DueOut:
    if due.member is not None:
        payer = PayerRef(id=due.member.id, name=due.member.name, phone=due.member.phone)
    else:  # instant collect without a registered member
        payer = PayerRef(id=due.id, name=due.payer_name or "", phone=due.payer_phone or "")
    return DueOut(
        id=due.id,
        branch_id=due.branch_id,
        payer=payer,
        member_id=due.member_id,
        group=Ref(id=due.group.id, name=due.group.name) if due.group else None,
        source=due.source,
        title=due.title,
        period_start=due.period_start,
        period_end=due.period_end,
        installment_seq=due.installment_seq,
        notes=due.notes,
        amount_paise=due.amount_paise,
        paid_paise=due.paid_paise,
        outstanding_paise=due.outstanding_paise,
        due_date=due.due_date,
        status=due.status,
        is_overdue=due.status in _UNPAID and due.due_date < today,
        event_id=due.event_id,
        link_sent_at=due.link_sent_at,
        last_reminded_at=due.last_reminded_at,
        created_at=due.created_at,
        last_paid_on=last_paid_on,
    )


async def _load(
    session: SessionDep, due_id: uuid.UUID, org_id: uuid.UUID, lock: bool = False
) -> Due:
    stmt = (
        select(Due)
        .where(Due.id == due_id, Due.org_id == org_id)
        .options(*_WITH_REFS, selectinload(Due.payments).selectinload(Payment.invoice))
        .execution_options(populate_existing=True)
    )
    if lock:
        stmt = stmt.with_for_update(of=Due)
    due = await session.scalar(stmt)
    if due is None:
        raise not_found("due")
    return due


async def _detail(session: SessionDep, due_id: uuid.UUID, org_id: uuid.UUID) -> DueDetail:
    due = await _load(session, due_id, org_id)
    token = await session.scalar(select(PayToken.token).where(PayToken.due_id == due.id))
    logs = (
        await session.scalars(
            select(NotificationLog)
            .where(NotificationLog.due_id == due.id)
            .order_by(NotificationLog.created_at.desc())
        )
    ).all()
    return DueDetail(
        **due_out(
            due, today_ist(), max((p.paid_on for p in due.payments), default=None)
        ).model_dump(),
        payments=[
            PaymentOut(
                id=p.id,
                amount_paise=p.amount_paise,
                mode=p.mode,
                paid_on=p.paid_on,
                reference=p.reference,
                gateway_payment_id=p.gateway_payment_id,
                notes=p.notes,
                invoice=InvoiceRef(id=p.invoice.id, number=p.invoice.number) if p.invoice else None,
                created_at=p.created_at,
            )
            for p in due.payments
        ],
        pay_url=pay_url(token) if token else None,
        notifications=[NotificationOut.model_validate(n) for n in logs],
    )


def _filter_status(stmt: Select, wanted: DueFilter, today: date) -> Select:
    if wanted == "overdue":
        return stmt.where(Due.status.in_(_UNPAID), Due.due_date < today)
    if wanted == "unpaid":
        return stmt.where(Due.status.in_(_UNPAID))
    return stmt.where(Due.status == DueStatus(wanted))


# Latest payment date per due; correlated, so it can sit in the select list and in ORDER BY.
_LAST_PAID = select(func.max(Payment.paid_on)).where(Payment.due_id == Due.id).scalar_subquery()

_SORT = {
    "due": Due.due_date,
    "paid": _LAST_PAID,
    "amount": Due.amount_paise,
    "balance": case(
        (Due.status == DueStatus.CANCELLED, 0), else_=Due.amount_paise - Due.paid_paise
    ),
}


async def due_list(
    admin: CurrentAdmin,
    branch_id: uuid.UUID | None = None,
    status_: Annotated[DueFilter | None, Query(alias="status")] = None,
    group_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    member_id: uuid.UUID | None = None,
    event_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    due_from: date | None = None,
    due_to: date | None = None,
    mode: PaymentMode | None = None,
    sort: DueSort | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Select:
    """The Transactions filters and order, shared by the list and its CSV export."""
    stmt = select(Due).where(Due.org_id == admin.org_id)
    if branch_id:
        stmt = stmt.where(Due.branch_id == branch_id)
    if status_:
        stmt = _filter_status(stmt, status_, today_ist())
    if group_id or event_id:  # any of the picked groups or events
        stmt = stmt.where(or_(Due.group_id.in_(group_id or []), Due.event_id.in_(event_id or [])))
    if member_id:
        stmt = stmt.where(Due.member_id == member_id)
    if due_from:
        stmt = stmt.where(Due.due_date >= due_from)
    if due_to:
        stmt = stmt.where(Due.due_date <= due_to)
    if mode:  # any payment by this method; a fee paid two ways matches both
        stmt = stmt.where(
            select(Payment.id).where(Payment.due_id == Due.id, Payment.mode == mode).exists()
        )
    if q and q.strip():
        q = q.strip()
        like = f"%{q}%"
        stmt = stmt.outerjoin(Member, Member.id == Due.member_id)
        conditions = [Member.name.ilike(like), Due.payer_name.ilike(like), Due.title.ilike(like)]
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 3:
            conditions += [Member.phone.contains(digits), Due.payer_phone.contains(digits)]
        stmt = stmt.where(or_(*conditions))
    # Unpaid tabs read best oldest-due first; everything else newest first.
    if sort:
        col = _SORT[sort.lstrip("-")]
        # Unpaid fees have no payment date: keep them at the end either way.
        return stmt.order_by((col.desc() if sort.startswith("-") else col).nulls_last(), Due.id)
    if status_ in ("pending", "partial", "overdue", "unpaid"):
        return stmt.order_by(Due.due_date, Due.id)
    return stmt.order_by(Due.created_at.desc(), Due.id)


DueList = Annotated[Select, Depends(due_list)]


@router.get("/dues", response_model=Page[DueOut])
async def list_dues(
    stmt: DueList,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[DueOut]:
    """The Transactions list. No status = "Recent" (newest first)."""
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = await session.execute(
        stmt.add_columns(_LAST_PAID)
        .options(*_WITH_REFS)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    today = today_ist()
    return Page(
        items=[due_out(d, today, last_paid) for d, last_paid in rows.all()],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


_EXPORT_MAX = 20000
_STATUS_LABEL = {
    "pending": "Pending",
    "partial": "Part paid",
    "paid": "Paid",
    "cancelled": "Cancelled",
}
_MODE_LABEL = {
    "online": "Payment link",
    "cash": "Cash",
    "upi_direct": "UPI",
    "bank_transfer": "Bank transfer",
    "cheque": "Cheque",
}


def _cell(v: str) -> str:
    """Names and notes are typed by people: stop a spreadsheet running them as formulas."""
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _phone(e164: str) -> str:
    d = e164.removeprefix("+91")
    return f"{d[:5]} {d[5:]}" if len(d) == 10 and d.isdigit() else e164


@router.get("/dues/export", response_class=Response)
async def export_dues(stmt: DueList, session: SessionDep) -> Response:
    """Everything the Transactions list shows with the same filters, as CSV."""
    rows = (
        await session.scalars(
            stmt.options(*_WITH_REFS, selectinload(Due.event), selectinload(Due.payments)).limit(
                _EXPORT_MAX + 1
            )
        )
    ).all()
    if len(rows) > _EXPORT_MAX:
        raise unprocessable(f"more than {_EXPORT_MAX:,} rows; narrow the filters and try again")
    today = today_ist()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "Payer",
            "Phone",
            "For",
            "Group or event",
            "Due date",
            "Amount (Rs)",
            "Paid (Rs)",
            "Balance (Rs)",
            "Status",
            "Paid by",
            "Last paid on",
            "Added on",
        ]
    )
    for d in rows:
        out = due_out(d, today)
        status_label = _STATUS_LABEL[d.status]
        if out.is_overdue:
            status_label = "Overdue" + (", part paid" if d.status == DueStatus.PARTIAL else "")
        modes = dict.fromkeys(_MODE_LABEL[p.mode] for p in d.payments)  # keeps first-seen order
        last = max((p.paid_on for p in d.payments), default=None)
        w.writerow(
            [
                _cell(out.payer.name),
                _cell(_phone(out.payer.phone)),
                _cell(d.title),
                _cell(d.group.name if d.group else d.event.title if d.event else ""),
                d.due_date.isoformat(),
                f"{d.amount_paise / 100:.2f}",
                f"{d.paid_paise / 100:.2f}",
                f"{out.outstanding_paise / 100:.2f}",
                status_label,
                ", ".join(modes),
                last.isoformat() if last else "",
                as_utc(d.created_at).astimezone(IST).date().isoformat(),
            ]
        )
    return Response(
        "\ufeff" + buf.getvalue(),  # BOM so Excel reads names in any script correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="transactions-{today}.csv"'},
    )


@router.post("/dues/remind", response_model=BulkSendOut)
async def remind_bulk(body: BulkRemindIn, stmt: DueList, session: SessionDep) -> BulkSendOut:
    """Send reminders for the ticked unpaid fees (the list filters, e.g. group_id, limit
    which ones count). Skips fees reminded in the last few hours and fees of members frozen
    in their group."""
    rows = (
        await session.scalars(
            stmt.where(Due.id.in_(body.due_ids), Due.status.in_(_UNPAID)).options(
                selectinload(Due.member), selectinload(Due.enrollment)
            )
        )
    ).all()
    cooldown = utc_now() - timedelta(hours=settings.manual_reminder_cooldown_hours)
    out = BulkSendOut(sent=0, skipped=0, failed=0)
    for due in rows:
        frozen = due.enrollment is not None and not due.enrollment.active
        if frozen or (due.last_reminded_at and as_utc(due.last_reminded_at) > cooldown):
            out.skipped += 1
            continue
        entry = await send_reminder(session, due)
        if entry is None or entry.status == NotificationStatus.SKIPPED:
            out.skipped += 1
        elif entry.status == NotificationStatus.SENT:
            out.sent += 1
        else:
            out.failed += 1
    await session.commit()
    return out


@router.post("/dues/send-links", response_model=BulkSendOut)
async def send_links_bulk(
    body: BulkSendIn, admin: CurrentAdmin, session: SessionDep
) -> BulkSendOut:
    """Send payment links for many dues (e.g. a filtered Pending tab)."""
    dues = (
        await session.scalars(
            select(Due)
            .where(Due.id.in_(body.due_ids), Due.org_id == admin.org_id)
            .options(selectinload(Due.member))
        )
    ).all()
    out = BulkSendOut(sent=0, skipped=len(set(body.due_ids)) - len(dues), failed=0)
    for due in dues:
        if due.status not in _UNPAID:
            out.skipped += 1
            continue
        entry = await send_payment_link(session, due)
        if entry is None or entry.status == NotificationStatus.SKIPPED:
            out.skipped += 1
        elif entry.status == NotificationStatus.SENT:
            out.sent += 1
        else:
            out.failed += 1
    await session.commit()
    return out


@router.get("/dues/{due_id}", response_model=DueDetail)
async def get_due(due_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> DueDetail:
    return await _detail(session, due_id, admin.org_id)


@router.post(
    "/dues/{due_id}/payments", response_model=DueDetail, status_code=status.HTTP_201_CREATED
)
async def record_offline_payment(
    due_id: uuid.UUID, body: OfflinePaymentIn, admin: CurrentAdmin, session: SessionDep
) -> DueDetail:
    """Record cash / direct UPI / bank / cheque. Partial amounts are allowed.
    An invoice/receipt is issued and (optionally) sent on WhatsApp."""
    due = await _load(session, due_id, admin.org_id, lock=True)
    paid_on = body.paid_on or today_ist()
    if paid_on > today_ist():
        raise unprocessable("payment date can't be in the future")
    _, invoice = await record_payment(
        session,
        due,
        body.amount_paise,
        body.mode,
        paid_on,
        reference=body.reference,
        notes=body.notes,
        recorded_by=admin.id,
    )
    await session.commit()
    if body.send_receipt:
        await send_receipt(session, due, invoice)
        await session.commit()
    return await _detail(session, due_id, admin.org_id)


@router.post("/dues/{due_id}/cancel", response_model=DueDetail)
async def cancel_due(due_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> DueDetail:
    """Cancel a due nobody has paid towards yet (fee waived, created by mistake...)."""
    due = await _load(session, due_id, admin.org_id, lock=True)
    if due.status != DueStatus.CANCELLED:
        if due.paid_paise > 0:
            raise unprocessable("this due has payments; refunds aren't supported yet")
        due.status = DueStatus.CANCELLED
        due.cancelled_at = utc_now()
        await session.commit()
    return await _detail(session, due_id, admin.org_id)


def _require_unpaid(due: Due) -> None:
    if due.status not in _UNPAID:
        raise unprocessable(f"this due is {due.status}; nothing to collect")


@router.post("/dues/{due_id}/send-link", response_model=DueDetail)
async def send_link(due_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> DueDetail:
    """Send (or re-send) the payment link on WhatsApp now."""
    due = await _load(session, due_id, admin.org_id)
    _require_unpaid(due)
    await send_payment_link(session, due)
    await session.commit()
    return await _detail(session, due_id, admin.org_id)


@router.post("/dues/{due_id}/remind", response_model=DueDetail)
async def remind(due_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> DueDetail:
    """Manual reminder, limited to one every few hours per due."""
    due = await _load(session, due_id, admin.org_id)
    _require_unpaid(due)
    hours = settings.manual_reminder_cooldown_hours
    if due.last_reminded_at and utc_now() - as_utc(due.last_reminded_at) < timedelta(hours=hours):
        raise unprocessable(f"a reminder was sent in the last {hours} hours")
    await send_reminder(session, due)
    await session.commit()
    return await _detail(session, due_id, admin.org_id)


@router.post("/instant-collect", response_model=DueDetail, status_code=status.HTTP_201_CREATED)
async def instant_collect(
    body: InstantCollectIn, admin: CurrentAdmin, session: SessionDep
) -> DueDetail:
    """One-off due for a member or any phone number; the link goes out immediately.

    The amount is exactly what the payer pays (GST pricing settings don't apply)."""
    await get_owned(session, Branch, body.branch_id, admin.org_id, "branch")
    if body.member_id:
        member = await get_owned(session, Member, body.member_id, admin.org_id, "member")
        if member.archived_at:
            raise unprocessable("this member is archived")
        if member.branch_id != body.branch_id:
            raise unprocessable("member belongs to a different branch")
    enrollment_id = None
    if body.group_id:
        group = await get_owned(session, Group, body.group_id, admin.org_id, "group")
        if group.branch_id != body.branch_id:
            raise unprocessable("group belongs to a different branch")
        if group.inactive_since:
            raise unprocessable("this group is inactive; switch it on first")
        if body.member_id:
            enrollment_id = await session.scalar(
                select(Enrollment.id).where(
                    Enrollment.group_id == group.id,
                    Enrollment.member_id == body.member_id,
                    Enrollment.active.is_(True),
                )
            )
            if enrollment_id is None:
                raise unprocessable("this member isn't active in the group")
    due = Due(
        org_id=admin.org_id,
        branch_id=body.branch_id,
        group_id=body.group_id,
        enrollment_id=enrollment_id,
        member_id=body.member_id,
        payer_name=body.payer_name,
        payer_phone=body.payer_phone,
        source=DueSource.INSTANT,
        title=body.title,
        notes=body.notes,
        amount_paise=body.amount_paise,
        due_date=body.due_date or today_ist(),
    )
    session.add(due)
    await session.commit()
    if body.send_link:
        due = await _load(session, due.id, admin.org_id)
        await send_payment_link(session, due)
        await session.commit()
    return await _detail(session, due.id, admin.org_id)


@router.post("/billing/run", response_model=BillingRunOut)
async def run_billing(admin: CurrentAdmin, session: SessionDep) -> BillingRunOut:
    """Generate any missing dues for this center now.

    The nightly worker does this for every center; this is the manual trigger.
    """
    created = await generate_dues(session, today_ist(), org_id=admin.org_id)
    await session.commit()
    return BillingRunOut(created=created)
