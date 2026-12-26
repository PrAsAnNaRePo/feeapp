"""The parents' page: sign in with a code emailed to the address a center keeps on the
student, then see each of your children's attendance. Read-only; no sign-up.

One email can belong to several children, even at different centers; a parent sees all of
them. Children at a suspended center (or archived) are hidden.
"""

import secrets
import uuid
from datetime import UTC, date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.api.v1.attendance import Month, _month_bounds
from app.core.deps import SessionDep
from app.core.security import (
    InvalidTokenError,
    create_parent_token,
    decode_parent_token,
    hash_login_code,
)
from app.integrations.email import EmailError, get_mailer
from app.models import (
    AttendanceRecord,
    ClassSession,
    Enrollment,
    Member,
    Organization,
    ParentLoginCode,
)
from app.models.enums import SessionStatus
from app.services.common import not_found, not_suspended, utc_now

router = APIRouter(prefix="/parent", tags=["parent"])

CODE_TTL = timedelta(minutes=5)
MAX_TRIES = 5  # wrong codes before that code stops working
MAX_CODES_PER_HOUR = 5  # per email, so nobody can run up the email bill

_NOT_FOUND = HTTPException(
    status.HTTP_404_NOT_FOUND,
    "we couldn't find this email. Ask your tuition center to add it.",
)
_PAUSED = HTTPException(
    status.HTTP_403_FORBIDDEN,
    "your tuition center's account is paused. Please contact your tuition center.",
)


class EmailIn(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class CodeIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")


class ParentTokenOut(BaseModel):
    access_token: str


class ChildGroup(BaseModel):
    id: uuid.UUID
    name: str


class Child(BaseModel):
    id: uuid.UUID
    name: str
    center: str
    groups: list[ChildGroup]  # groups that take attendance


class ParentMeOut(BaseModel):
    email: str
    children: list[Child]


class Day(BaseModel):
    date: date
    status: Literal["present", "absent", "cancelled"]


class GroupMonth(BaseModel):
    id: uuid.UUID
    name: str
    days: list[Day]
    present: int
    absent: int


class ChildMonth(BaseModel):
    month: str
    groups: list[GroupMonth]


def _members(email: str):
    """The children this email can see: not archived, at a center that isn't suspended."""
    return select(Member).where(
        Member.email == email, Member.archived_at.is_(None), not_suspended(Member.org_id)
    )


async def _has_children(session: SessionDep, email: str) -> bool:
    return bool(await session.scalar(select(func.count()).select_from(_members(email).subquery())))


# ---- sign in ------------------------------------------------------------------


@router.post("/auth/code", status_code=status.HTTP_204_NO_CONTENT)
async def send_code(body: EmailIn, session: SessionDep) -> None:
    """Email a 6-digit sign-in code to a parent's address on file."""
    email = body.email
    on_file = await session.scalar(
        select(func.count())
        .select_from(Member)
        .where(Member.email == email, Member.archived_at.is_(None))
    )
    if not on_file:
        raise _NOT_FOUND
    if not await _has_children(session, email):
        raise _PAUSED
    now = utc_now()
    recent = await session.scalar(
        select(func.count())
        .select_from(ParentLoginCode)
        .where(
            ParentLoginCode.email == email,
            ParentLoginCode.created_at > now - timedelta(hours=1),
        )
    )
    if (recent or 0) >= MAX_CODES_PER_HOUR:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many codes asked for. Please wait an hour and try again.",
        )
    code = f"{secrets.randbelow(1_000_000):06d}"
    session.add(
        ParentLoginCode(
            email=email, code_hash=hash_login_code(email, code), expires_at=now + CODE_TTL
        )
    )
    try:
        await get_mailer().send(
            email,
            f"{code} is your FeeLink sign-in code",
            f"Your sign-in code is {code}.\n\n"
            f"It works for {CODE_TTL.seconds // 60} minutes. If you didn't ask for it, you "
            "can ignore this email.",
        )
    except EmailError:
        await session.rollback()  # a code that never arrived doesn't count against the limit
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "couldn't send the code. Please try again."
        ) from None
    await session.commit()


@router.post("/auth/verify", response_model=ParentTokenOut)
async def verify_code(body: CodeIn, session: SessionDep) -> ParentTokenOut:
    email = body.email
    latest = await session.scalar(
        select(ParentLoginCode)
        .where(ParentLoginCode.email == email, ParentLoginCode.used_at.is_(None))
        .order_by(ParentLoginCode.created_at.desc())
        .limit(1)
    )
    now = utc_now()
    if latest is None or _aware(latest.expires_at) < now:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "this code has expired. Ask for a new one."
        )
    # Count the try first, in one statement, so parallel guesses can't get past the limit.
    counted = await session.execute(
        update(ParentLoginCode)
        .where(ParentLoginCode.id == latest.id, ParentLoginCode.attempts < MAX_TRIES)
        .values(attempts=ParentLoginCode.attempts + 1)
    )
    await session.commit()
    if counted.rowcount == 0:  # type: ignore[attr-defined]
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "too many wrong tries. Ask for a new code."
        )
    if not secrets.compare_digest(latest.code_hash, hash_login_code(email, body.code)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "that code isn't right")
    used = await session.execute(
        update(ParentLoginCode)
        .where(ParentLoginCode.id == latest.id, ParentLoginCode.used_at.is_(None))
        .values(used_at=now)
    )
    await session.commit()
    if used.rowcount == 0:  # type: ignore[attr-defined]  # same code, used just now
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "this code has expired. Ask for a new one."
        )
    if not await _has_children(session, email):
        raise _PAUSED
    return ParentTokenOut(access_token=create_parent_token(email))


def _aware(ts):
    """SQLite (tests) hands back naive UTC timestamps."""
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


# ---- signed in ----------------------------------------------------------------

_bearer = HTTPBearer(auto_error=False)
_SIGNED_OUT = HTTPException(
    status.HTTP_401_UNAUTHORIZED, "not authenticated", headers={"WWW-Authenticate": "Bearer"}
)


async def get_parent_email(
    session: SessionDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """The signed-in parent's email. Signed out once none of their children are visible
    (email changed by the center, child archived, center suspended)."""
    if creds is None:
        raise _SIGNED_OUT
    try:
        email = decode_parent_token(creds.credentials)
    except InvalidTokenError:
        raise _SIGNED_OUT from None
    if not await _has_children(session, email):
        raise _SIGNED_OUT
    return email


ParentEmail = Annotated[str, Depends(get_parent_email)]


@router.get("/me", response_model=ParentMeOut)
async def me(email: ParentEmail, session: SessionDep) -> ParentMeOut:
    rows = (
        await session.execute(
            _members(email)
            .add_columns(Organization.name)
            .join(Organization, Organization.id == Member.org_id)
            .options(selectinload(Member.enrollments).selectinload(Enrollment.group))
            .order_by(Member.name)
        )
    ).all()
    children = []
    for member, center in rows:
        groups = {
            e.group.id: ChildGroup(id=e.group.id, name=e.group.name)
            for e in sorted(member.enrollments, key=lambda e: e.joined_on)
            if e.group.attendance_enabled
        }
        children.append(
            Child(id=member.id, name=member.name, center=center, groups=list(groups.values()))
        )
    return ParentMeOut(email=email, children=children)


@router.get("/children/{member_id}/attendance", response_model=ChildMonth)
async def child_attendance(
    member_id: uuid.UUID, month: Month, email: ParentEmail, session: SessionDep
) -> ChildMonth:
    """One child's classes in a month, per group: present, absent, or cancelled."""
    member = await session.scalar(
        _members(email)
        .where(Member.id == member_id)
        .options(selectinload(Member.enrollments).selectinload(Enrollment.group))
    )
    if member is None:
        raise not_found("student")
    start, end = _month_bounds(month)
    spans: dict[uuid.UUID, list[Enrollment]] = {}
    for e in member.enrollments:
        if e.group.attendance_enabled and e.joined_on <= end and (e.left_on or end) >= start:
            spans.setdefault(e.group_id, []).append(e)

    marks = (
        await session.execute(
            select(ClassSession.group_id, ClassSession.held_on, AttendanceRecord.status)
            .join(AttendanceRecord, AttendanceRecord.session_id == ClassSession.id)
            .where(
                AttendanceRecord.member_id == member.id,
                ClassSession.held_on.between(start, end),
                ClassSession.group_id.in_(spans),
            )
        )
    ).all()
    cancelled = (
        await session.execute(
            select(ClassSession.group_id, ClassSession.held_on).where(
                ClassSession.group_id.in_(spans),
                ClassSession.held_on.between(start, end),
                ClassSession.status == SessionStatus.CANCELLED,
            )
        )
    ).all()

    days: dict[uuid.UUID, list[Day]] = {gid: [] for gid in spans}
    for gid, held_on, mark in marks:
        days[gid].append(Day(date=held_on, status=mark.value))
    for gid, held_on in cancelled:
        if any(e.joined_on <= held_on <= (e.left_on or end) for e in spans[gid]):
            days[gid].append(Day(date=held_on, status="cancelled"))

    groups = []
    for gid, enrollments in spans.items():
        ds = sorted(days[gid], key=lambda d: d.date)
        groups.append(
            GroupMonth(
                id=gid,
                name=enrollments[0].group.name,
                days=ds,
                present=sum(d.status == "present" for d in ds),
                absent=sum(d.status == "absent" for d in ds),
            )
        )
    return ChildMonth(month=month, groups=sorted(groups, key=lambda g: g.name.lower()))
