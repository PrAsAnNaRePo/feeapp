"""Attendance per group, and closing a month for attendance-based billing."""

import uuid
from calendar import monthrange
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentAdmin, CurrentUser, SessionDep
from app.models import Admin, AttendanceRecord, Branch, ClassSession, Due, Enrollment, Group, Member
from app.models.enums import AttendanceStatus, BillingType, DueSource, DueStatus, SessionStatus
from app.services.billing import period_label
from app.services.common import in_pause, today_ist, unprocessable
from app.services.groups import group_for
from app.services.money import priced_for_branch

router = APIRouter(prefix="/groups/{group_id}/attendance", tags=["attendance"])

Month = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")]


class RosterMember(BaseModel):
    id: uuid.UUID
    name: str
    joined_on: date
    left_on: date | None
    active: bool  # false = frozen in this group: shown greyed, can't be marked after left_on
    pauses: list[tuple[date, date]]  # finished freezes; the days strictly between are locked


class SessionOut(BaseModel):
    date: date
    status: SessionStatus
    marks: dict[uuid.UUID, AttendanceStatus]


class MonthSheet(BaseModel):
    month: str
    scheduled_dates: list[date]  # working days in the month within the group's dates
    members: list[RosterMember]
    sessions: list[SessionOut]


class Mark(BaseModel):
    member_id: uuid.UUID
    status: AttendanceStatus


class DayIn(BaseModel):
    status: SessionStatus = SessionStatus.HELD
    marks: Annotated[list[Mark], Field(max_length=1000)] = []


class MemberSummary(BaseModel):
    member: RosterMember
    present: int
    absent: int
    amount_paise: int  # what attendance billing would charge (attendance groups)
    billed_due_id: uuid.UUID | None


class MonthSummary(BaseModel):
    month: str
    classes_held: int
    billing_type: BillingType
    rate_per_class_paise: int | None
    closed: bool  # every billable member already has a due for this month
    members: list[MemberSummary]


class CloseOut(BaseModel):
    created: int


def _month_bounds(month: str) -> tuple[date, date]:
    start = date.fromisoformat(f"{month}-01")
    return start, start.replace(day=monthrange(start.year, start.month)[1])


async def _group(session: SessionDep, group_id: uuid.UUID, user: Admin) -> Group:
    group = await group_for(session, group_id, user)
    if not group.attendance_enabled:
        raise unprocessable("attendance isn't enabled for this group")
    return group


def _require_active(group: Group) -> None:
    if group.inactive_since:
        raise unprocessable("this group is inactive; switch it on first")


async def _roster(session: SessionDep, group: Group, start: date, end: date) -> list[Enrollment]:
    """Enrollments overlapping [start, end], plus frozen members (shown greyed), newest
    first per member."""
    rows = await session.scalars(
        select(Enrollment)
        .join(Member, Member.id == Enrollment.member_id)
        .where(
            Enrollment.group_id == group.id,
            Enrollment.joined_on <= end,
            or_(
                Enrollment.left_on.is_(None),
                Enrollment.left_on >= start,
                and_(Enrollment.active.is_(False), Member.archived_at.is_(None)),
            ),
        )
        .options(selectinload(Enrollment.member))
        .order_by(Enrollment.joined_on.desc())
    )
    return list(rows.all())


def _roster_members(enrollments: list[Enrollment]) -> list[RosterMember]:
    seen: dict[uuid.UUID, RosterMember] = {}
    for e in enrollments:  # newest enrollment per member wins
        seen.setdefault(
            e.member_id,
            RosterMember(
                id=e.member_id,
                name=e.member.name,
                joined_on=e.joined_on,
                left_on=e.left_on,
                active=e.active,
                pauses=[(date.fromisoformat(a), date.fromisoformat(b)) for a, b in e.pauses],
            ),
        )
    return sorted(seen.values(), key=lambda m: m.name.lower())


async def _sessions(
    session: SessionDep, group: Group, start: date, end: date
) -> list[ClassSession]:
    rows = await session.scalars(
        select(ClassSession)
        .where(ClassSession.group_id == group.id, ClassSession.held_on.between(start, end))
        .options(selectinload(ClassSession.records))
        .order_by(ClassSession.held_on)
    )
    return list(rows.all())


@router.get("", response_model=MonthSheet)
async def month_sheet(
    group_id: uuid.UUID, month: Month, admin: CurrentUser, session: SessionDep
) -> MonthSheet:
    """Everything the attendance grid needs for one month."""
    group = await _group(session, group_id, admin)
    start, end = _month_bounds(month)
    scheduled = []
    day = start
    while day <= end:
        if day.isoweekday() in group.working_days:
            scheduled.append(day)
        day += timedelta(days=1)
    return MonthSheet(
        month=month,
        scheduled_dates=scheduled,
        members=_roster_members(await _roster(session, group, start, end)),
        sessions=[
            SessionOut(
                date=s.held_on, status=s.status, marks={r.member_id: r.status for r in s.records}
            )
            for s in await _sessions(session, group, start, end)
        ],
    )


@router.put("/{day}", response_model=SessionOut)
async def mark_day(
    group_id: uuid.UUID, day: date, body: DayIn, admin: CurrentUser, session: SessionDep
) -> SessionOut:
    """Save one day's attendance (replaces that day's marks). Extra classes on
    non-working days are allowed. Mark a day cancelled with status=cancelled."""
    group = await _group(session, group_id, admin)
    _require_active(group)
    if day > today_ist():
        raise unprocessable("can't mark attendance for a future date")
    if body.status == SessionStatus.CANCELLED and body.marks:
        raise unprocessable("a cancelled class has no attendance marks")

    ids = [m.member_id for m in body.marks]
    if len(set(ids)) != len(ids):
        raise unprocessable("a member is marked twice")
    enrolled_that_day = {
        e.member_id
        for e in await _roster(session, group, day, day)
        if e.joined_on <= day
        and (e.left_on is None or e.left_on >= day)
        and not in_pause(e.pauses, day)
    }
    stray = [str(i) for i in ids if i not in enrolled_that_day]
    if stray:
        raise unprocessable(f"not in this group on {day.isoformat()}: {', '.join(stray)}")

    cls = await session.scalar(
        select(ClassSession)
        .where(ClassSession.group_id == group.id, ClassSession.held_on == day)
        .options(selectinload(ClassSession.records))
    )
    if cls is None:
        cls = ClassSession(org_id=admin.org_id, group_id=group.id, held_on=day, records=[])
        session.add(cls)
    cls.status = body.status
    cls.records.clear()
    await session.flush()  # delete old marks before inserting new ones (unique per member)
    cls.records.extend(AttendanceRecord(member_id=m.member_id, status=m.status) for m in body.marks)
    await session.commit()
    return SessionOut(
        date=day, status=cls.status, marks={m.member_id: m.status for m in body.marks}
    )


async def _summary(
    session: SessionDep, group: Group, month: str
) -> tuple[MonthSummary, dict[uuid.UUID, Enrollment]]:
    start, end = _month_bounds(month)
    enrollments = await _roster(session, group, start, end)
    latest: dict[uuid.UUID, Enrollment] = {}
    for e in enrollments:
        latest.setdefault(e.member_id, e)
    sessions = [
        s for s in await _sessions(session, group, start, end) if s.status == SessionStatus.HELD
    ]
    counts: dict[uuid.UUID, dict[AttendanceStatus, int]] = {}
    for s in sessions:
        for r in s.records:
            counts.setdefault(r.member_id, {}).setdefault(r.status, 0)
            counts[r.member_id][r.status] += 1

    await session.refresh(group, ["fee_plan"])
    rate = group.fee_plan.rate_per_class_paise
    billed = dict(
        (
            await session.execute(
                select(Due.member_id, Due.id).where(
                    Due.group_id == group.id,
                    Due.billing_key == f"a:{month}",
                    Due.status != DueStatus.CANCELLED,
                )
            )
        ).all()
    )
    members = []
    for rm in _roster_members(enrollments):
        c = counts.get(rm.id, {})
        present = c.get(AttendanceStatus.PRESENT, 0)
        members.append(
            MemberSummary(
                member=rm,
                present=present,
                absent=c.get(AttendanceStatus.ABSENT, 0),
                amount_paise=present * rate if rate else 0,
                billed_due_id=billed.get(rm.id),
            )
        )
    billable = [m for m in members if m.amount_paise > 0]
    return (
        MonthSummary(
            month=month,
            classes_held=len(sessions),
            billing_type=group.billing_type,
            rate_per_class_paise=rate,
            closed=bool(billable) and all(m.billed_due_id for m in billable),
            members=members,
        ),
        latest,
    )


@router.get("/summary", response_model=MonthSummary)
async def month_summary(
    group_id: uuid.UUID, month: Month, admin: CurrentAdmin, session: SessionDep
) -> MonthSummary:
    """Per-member counts for the month, and the bill attendance-based groups would get."""
    group = await _group(session, group_id, admin)
    return (await _summary(session, group, month))[0]


@router.post("/close", response_model=CloseOut)
async def close_month(
    group_id: uuid.UUID, month: Month, admin: CurrentAdmin, session: SessionDep
) -> CloseOut:
    """Bill an attendance-based group for a finished month: classes present x rate.

    Safe to repeat: members already billed for the month are skipped, so attendance
    corrected later for someone not yet billed can still be billed."""
    group = await _group(session, group_id, admin)
    _require_active(group)
    if group.billing_type != BillingType.ATTENDANCE:
        raise unprocessable("only attendance-based groups are billed this way")
    start, end = _month_bounds(month)
    today = today_ist()
    if end >= today:
        raise unprocessable("the month isn't over yet")
    summary, latest = await _summary(session, group, month)
    branch = await session.get(Branch, group.branch_id)
    assert branch is not None
    created = 0
    for m in summary.members:
        if m.amount_paise <= 0 or m.billed_due_id:
            continue
        member = await session.get(Member, m.member.id)
        if member is None or member.archived_at:
            continue
        session.add(
            Due(
                org_id=group.org_id,
                branch_id=group.branch_id,
                member_id=m.member.id,
                enrollment_id=latest[m.member.id].id,
                group_id=group.id,
                billing_key=f"a:{month}",
                source=DueSource.ATTENDANCE,
                title=f"{group.name} · {period_label(start, end)} ({m.present} classes)",
                period_start=start,
                period_end=end,
                amount_paise=priced_for_branch(m.amount_paise, branch),
                due_date=today,
            )
        )
        created += 1
    await session.commit()
    return CloseOut(created=created)
