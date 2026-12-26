import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch, Due, Enrollment, Event, Member
from app.models.enums import DueSource, DueStatus, NotificationStatus
from app.schemas.common import PositivePaise, Schema
from app.services.common import get_owned, reject_nulls, unprocessable, utc_now
from app.services.messaging import send_payment_link
from app.services.money import priced_for_branch

router = APIRouter(prefix="/events", tags=["events"])

Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Description = Annotated[str, StringConstraints(max_length=1000)]


class EventCreate(Schema):
    branch_id: uuid.UUID
    title: Title
    description: Description | None = None
    event_date: date
    amount_paise: PositivePaise


class EventUpdate(Schema):
    title: Title | None = None
    description: Description | None = None
    event_date: date | None = None
    amount_paise: PositivePaise | None = None  # only before anyone is invited


class EventOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    title: str
    description: str | None
    event_date: date
    amount_paise: int
    invited: int
    paid: int
    collected_paise: int
    outstanding_paise: int
    archived_at: datetime | None
    created_at: datetime


class InviteIn(Schema):
    member_ids: Annotated[list[uuid.UUID], Field(max_length=2000)] = []
    group_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    send_links: bool = True


class InviteOut(BaseModel):
    invited: int
    already_invited: int
    links_sent: int


async def _stats(session: SessionDep, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple]:
    if not event_ids:
        return {}
    rows = await session.execute(
        select(
            Due.event_id,
            func.count(),
            func.sum(Due.paid_paise),
            func.sum(Due.amount_paise - Due.paid_paise),
        )
        .where(Due.event_id.in_(event_ids), Due.status != DueStatus.CANCELLED)
        .group_by(Due.event_id)
    )
    paid_counts = dict(
        (
            await session.execute(
                select(Due.event_id, func.count())
                .where(Due.event_id.in_(event_ids), Due.status == DueStatus.PAID)
                .group_by(Due.event_id)
            )
        ).all()
    )
    return {
        eid: (n, paid_counts.get(eid, 0), int(collected or 0), int(outstanding or 0))
        for eid, n, collected, outstanding in rows.all()
    }


def _out(e: Event, stats: tuple | None) -> EventOut:
    invited, paid, collected, outstanding = stats or (0, 0, 0, 0)
    return EventOut(
        id=e.id,
        branch_id=e.branch_id,
        title=e.title,
        description=e.description,
        event_date=e.event_date,
        amount_paise=e.amount_paise,
        invited=invited,
        paid=paid,
        collected_paise=collected,
        outstanding_paise=outstanding,
        archived_at=e.archived_at,
        created_at=e.created_at,
    )


@router.get("", response_model=list[EventOut])
async def list_events(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> list[EventOut]:
    stmt = select(Event).where(Event.org_id == admin.org_id)
    if branch_id:
        stmt = stmt.where(Event.branch_id == branch_id)
    if not include_archived:
        stmt = stmt.where(Event.archived_at.is_(None))
    events = list((await session.scalars(stmt.order_by(Event.event_date.desc()))).all())
    stats = await _stats(session, [e.id for e in events])
    return [_out(e, stats.get(e.id)) for e in events]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
async def create_event(body: EventCreate, admin: CurrentAdmin, session: SessionDep) -> EventOut:
    await get_owned(session, Branch, body.branch_id, admin.org_id, "branch")
    event = Event(org_id=admin.org_id, **body.model_dump())
    session.add(event)
    await session.commit()
    return _out(event, None)


@router.get("/{event_id}", response_model=EventOut)
async def get_event(event_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> EventOut:
    event = await get_owned(session, Event, event_id, admin.org_id, "event")
    return _out(event, (await _stats(session, [event.id])).get(event.id))


@router.patch("/{event_id}", response_model=EventOut)
async def update_event(
    event_id: uuid.UUID, body: EventUpdate, admin: CurrentAdmin, session: SessionDep
) -> EventOut:
    event = await get_owned(session, Event, event_id, admin.org_id, "event")
    data = body.model_dump(exclude_unset=True)
    reject_nulls(data, {"title", "event_date", "amount_paise"})
    stats = (await _stats(session, [event.id])).get(event.id)
    if "amount_paise" in data and data["amount_paise"] != event.amount_paise and stats:
        raise unprocessable("the amount can't change after people are invited")
    for key, value in data.items():
        setattr(event, key, value)
    await session.commit()
    return _out(event, stats)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_event(event_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> Response:
    event = await get_owned(session, Event, event_id, admin.org_id, "event")
    if event.archived_at is None:
        event.archived_at = utc_now()
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{event_id}/invite", response_model=InviteOut)
async def invite(
    event_id: uuid.UUID, body: InviteIn, admin: CurrentAdmin, session: SessionDep
) -> InviteOut:
    """Create a due for each member (picked directly and/or via whole groups)."""
    event = await get_owned(session, Event, event_id, admin.org_id, "event")
    if event.archived_at:
        raise unprocessable("this event is archived")
    if not body.member_ids and not body.group_ids:
        raise unprocessable("pick members or groups to invite")

    ids = set(body.member_ids)
    if body.group_ids:
        ids |= set(
            (
                await session.scalars(
                    select(Enrollment.member_id).where(
                        Enrollment.group_id.in_(body.group_ids),
                        Enrollment.org_id == admin.org_id,
                        Enrollment.active.is_(True),
                    )
                )
            ).all()
        )
    members = (
        await session.scalars(
            select(Member).where(
                Member.id.in_(ids),
                Member.org_id == admin.org_id,
                Member.branch_id == event.branch_id,
                Member.archived_at.is_(None),
            )
        )
    ).all()
    if len(members) != len(ids) and body.member_ids:
        found = {m.id for m in members}
        missing = [str(i) for i in body.member_ids if i not in found]
        if missing:
            raise unprocessable(f"not active members of this branch: {', '.join(missing)}")

    existing = {
        d.member_id: d
        for d in (await session.scalars(select(Due).where(Due.event_id == event.id))).all()
    }
    branch = await session.get(Branch, event.branch_id)
    assert branch is not None
    amount = priced_for_branch(event.amount_paise, branch)
    new: list[Due] = []
    for m in members:
        due = existing.get(m.id)
        if due is None:
            due = Due(
                org_id=event.org_id,
                branch_id=event.branch_id,
                member_id=m.id,
                event_id=event.id,
                source=DueSource.EVENT,
                title=event.title,
            )
            session.add(due)
        elif due.status != DueStatus.CANCELLED:
            continue  # already invited
        # New, or removed earlier (cancelled, so nothing was paid): one fee per person per
        # event, so a removed person's fee is brought back rather than duplicated.
        due.status = DueStatus.PENDING
        due.cancelled_at = None
        due.amount_paise = amount
        due.due_date = event.event_date
        due.link_sent_at = None
        due.last_reminded_at = None
        new.append(due)
    await session.commit()

    sent = 0
    if body.send_links and new:
        dues = (
            await session.scalars(
                select(Due).where(Due.id.in_([d.id for d in new])).options(selectinload(Due.member))
            )
        ).all()
        for due in dues:
            entry = await send_payment_link(session, due)
            sent += bool(entry and entry.status == NotificationStatus.SENT)
        await session.commit()
    return InviteOut(invited=len(new), already_invited=len(members) - len(new), links_sent=sent)
