"""Teachers: the owner adds them and gives them groups; teachers see only those groups
(attendance, and a member list with phones). No fees anywhere on their side."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import EmailStr, Field, field_validator
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core.deps import CurrentAdmin, CurrentUser, SessionDep
from app.core.security import hash_password
from app.models import Admin, Enrollment, Group, Member
from app.models.enums import Role
from app.models.org import teacher_groups
from app.schemas.common import Name, Schema
from app.services.common import conflict, get_owned, unprocessable
from app.services.groups import active_member_counts, group_for

router = APIRouter(tags=["teachers"])

Password = Annotated[str, Field(min_length=8, max_length=128)]
GroupIds = Annotated[list[uuid.UUID], Field(max_length=500)]


class TeacherIn(Schema):
    name: Name
    email: EmailStr
    password: Password
    group_ids: GroupIds = []

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class TeacherUpdate(Schema):
    name: Name | None = None
    password: Password | None = None  # the owner resets it
    active: bool | None = None  # off = can't sign in
    group_ids: GroupIds | None = None


class TeacherOut(Schema):
    id: uuid.UUID
    name: str
    email: str
    active: bool
    group_ids: list[uuid.UUID]
    last_login_at: datetime | None


class TeachGroupOut(Schema):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    working_days: list[int]
    attendance_enabled: bool
    active: bool
    member_count: int


class TeachMemberOut(Schema):
    id: uuid.UUID
    name: str
    phone: str
    guardian_phone: str | None
    active: bool  # false = frozen in this group


# ---- owner: manage teachers ------------------------------------------------------------------


async def _group_ids(
    session: SessionDep, admin_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    rows = await session.execute(
        select(teacher_groups.c.admin_id, teacher_groups.c.group_id).where(
            teacher_groups.c.admin_id.in_(admin_ids)
        )
    )
    out: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in admin_ids}
    for admin_id, group_id in rows.all():
        out[admin_id].append(group_id)
    return out


async def _set_groups(
    session: SessionDep, teacher: Admin, group_ids: list[uuid.UUID], org_id: uuid.UUID
) -> None:
    ids = list(dict.fromkeys(group_ids))
    if ids:
        owned = await session.scalars(
            select(Group.id).where(Group.id.in_(ids), Group.org_id == org_id)
        )
        if len(owned.all()) != len(ids):
            raise unprocessable("one of the groups isn't in this center")
    await session.execute(delete(teacher_groups).where(teacher_groups.c.admin_id == teacher.id))
    if ids:
        await session.execute(
            insert(teacher_groups), [{"admin_id": teacher.id, "group_id": g} for g in ids]
        )


def _out(t: Admin, group_ids: list[uuid.UUID]) -> TeacherOut:
    return TeacherOut(
        id=t.id,
        name=t.name,
        email=t.email,
        active=t.is_active,
        group_ids=group_ids,
        last_login_at=t.last_login_at,
    )


@router.get("/teachers", response_model=list[TeacherOut])
async def list_teachers(admin: CurrentAdmin, session: SessionDep) -> list[TeacherOut]:
    teachers = (
        await session.scalars(
            select(Admin)
            .where(Admin.org_id == admin.org_id, Admin.role == Role.TEACHER)
            .order_by(Admin.name)
        )
    ).all()
    groups = await _group_ids(session, [t.id for t in teachers])
    return [_out(t, groups[t.id]) for t in teachers]


@router.post("/teachers", response_model=TeacherOut, status_code=status.HTTP_201_CREATED)
async def add_teacher(body: TeacherIn, admin: CurrentAdmin, session: SessionDep) -> TeacherOut:
    """A login for a teacher. The owner shares the email and password with them."""
    if await session.scalar(select(Admin.id).where(Admin.email == body.email)):
        raise conflict("an account with this email already exists")
    teacher = Admin(
        org_id=admin.org_id,
        email=body.email,
        name=body.name,
        role=Role.TEACHER,
        password_hash=await run_in_threadpool(hash_password, body.password),
    )
    session.add(teacher)
    await session.flush()
    await _set_groups(session, teacher, body.group_ids, admin.org_id)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict("an account with this email already exists") from None
    return _out(teacher, (await _group_ids(session, [teacher.id]))[teacher.id])


@router.patch("/teachers/{teacher_id}", response_model=TeacherOut)
async def update_teacher(
    teacher_id: uuid.UUID, body: TeacherUpdate, admin: CurrentAdmin, session: SessionDep
) -> TeacherOut:
    teacher = await get_owned(session, Admin, teacher_id, admin.org_id, "teacher")
    if teacher.role != Role.TEACHER:
        raise unprocessable("only teachers can be changed here")
    if body.name is not None:
        teacher.name = body.name
    if body.password is not None:
        teacher.password_hash = await run_in_threadpool(hash_password, body.password)
    if body.active is not None:
        teacher.is_active = body.active
    if body.group_ids is not None:
        await _set_groups(session, teacher, body.group_ids, admin.org_id)
    await session.commit()
    return _out(teacher, (await _group_ids(session, [teacher.id]))[teacher.id])


# ---- teacher: their groups ----------------------------------------------------------------------


def _teach_group(g: Group, counts: dict[uuid.UUID, int]) -> TeachGroupOut:
    return TeachGroupOut(
        id=g.id,
        branch_id=g.branch_id,
        name=g.name,
        working_days=g.working_days,
        attendance_enabled=g.attendance_enabled,
        active=g.inactive_since is None,
        member_count=counts.get(g.id, 0),
    )


@router.get("/teach/groups", response_model=list[TeachGroupOut])
async def my_groups(user: CurrentUser, session: SessionDep) -> list[TeachGroupOut]:
    """The groups this teacher has been given."""
    groups = (
        await session.scalars(
            select(Group)
            .join(teacher_groups, teacher_groups.c.group_id == Group.id)
            .where(teacher_groups.c.admin_id == user.id, Group.org_id == user.org_id)
            .order_by(Group.name)
        )
    ).all()
    counts = await active_member_counts(session, [g.id for g in groups])
    return [_teach_group(g, counts) for g in groups]


@router.get("/teach/groups/{group_id}", response_model=TeachGroupOut)
async def my_group(group_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> TeachGroupOut:
    group = await group_for(session, group_id, user)
    return _teach_group(group, await active_member_counts(session, [group.id]))


@router.get("/teach/groups/{group_id}/members", response_model=list[TeachMemberOut])
async def my_group_members(
    group_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> list[TeachMemberOut]:
    """Names and phone numbers, active members first."""
    group = await group_for(session, group_id, user)
    rows = await session.scalars(
        select(Enrollment)
        .join(Member, Member.id == Enrollment.member_id)
        .where(Enrollment.group_id == group.id, Member.archived_at.is_(None))
        .options(selectinload(Enrollment.member))
        .order_by(Enrollment.active.desc(), Enrollment.joined_on.desc())
    )
    latest: dict[uuid.UUID, Enrollment] = {}
    for e in rows.all():  # the active one, else the most recent
        latest.setdefault(e.member_id, e)
    return sorted(
        (
            TeachMemberOut(
                id=e.member_id,
                name=e.member.name,
                phone=e.member.phone,
                guardian_phone=e.member.guardian_phone,
                active=e.active,
            )
            for e in latest.values()
        ),
        key=lambda m: (not m.active, m.name.lower()),
    )
