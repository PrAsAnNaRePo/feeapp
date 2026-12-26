import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch, CustomFieldDef, Enrollment, Member
from app.schemas.common import Page
from app.schemas.member import MemberCreate, MemberOut, MemberUpdate
from app.services.common import (
    get_owned,
    not_found,
    reject_nulls,
    today_ist,
    unprocessable,
    utc_now,
)
from app.services.custom_fields import clean_custom_fields
from app.services.members import members_out

router = APIRouter(prefix="/members", tags=["members"])

WITH_GROUPS = selectinload(Member.enrollments).selectinload(Enrollment.group)


async def _field_defs(session: SessionDep, org_id: uuid.UUID) -> list[CustomFieldDef]:
    rows = await session.scalars(select(CustomFieldDef).where(CustomFieldDef.org_id == org_id))
    return list(rows.all())


async def _load(session: SessionDep, member_id: uuid.UUID, org_id: uuid.UUID) -> Member:
    member = await session.scalar(
        select(Member)
        .where(Member.id == member_id, Member.org_id == org_id)
        .options(WITH_GROUPS)
        .execution_options(populate_existing=True)
    )
    if member is None:
        raise not_found("member")
    return member


def _search(stmt: Select, q: str) -> Select:
    like = f"%{q}%"
    conditions = [Member.name.ilike(like), Member.guardian_name.ilike(like)]
    digits = re.sub(r"\D", "", q)
    if len(digits) >= 3:
        conditions += [Member.phone.contains(digits), Member.guardian_phone.contains(digits)]
    return stmt.where(or_(*conditions))


def member_query(
    org_id: uuid.UUID,
    branch_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    q: str | None = None,
    include_archived: bool = False,
) -> Select:
    """Shared by the list and the Excel export."""
    stmt = select(Member).where(Member.org_id == org_id)
    if branch_id:
        stmt = stmt.where(Member.branch_id == branch_id)
    if not include_archived:
        stmt = stmt.where(Member.archived_at.is_(None))
    if group_id:
        stmt = stmt.where(
            Member.id.in_(
                select(Enrollment.member_id).where(
                    Enrollment.group_id == group_id,
                    Enrollment.org_id == org_id,
                    Enrollment.active.is_(True),
                )
            )
        )
    if q and q.strip():
        stmt = _search(stmt, q.strip())
    return stmt


@router.get("", response_model=Page[MemberOut])
async def list_members(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_archived: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[MemberOut]:
    """List members. Omit branch_id for "All branches"."""
    stmt = member_query(admin.org_id, branch_id, group_id, q, include_archived)

    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.scalars(
        stmt.options(WITH_GROUPS)
        .order_by(func.lower(Member.name), Member.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return Page(
        items=await members_out(session, list(rows.all())),
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def create_member(body: MemberCreate, admin: CurrentAdmin, session: SessionDep) -> MemberOut:
    await get_owned(session, Branch, body.branch_id, admin.org_id, "branch")
    defs = await _field_defs(session, admin.org_id)
    member = Member(
        org_id=admin.org_id,
        **body.model_dump(exclude={"custom_fields"}),
        custom_fields=clean_custom_fields(defs, body.custom_fields),
    )
    session.add(member)
    await session.commit()
    return (await members_out(session, [await _load(session, member.id, admin.org_id)]))[0]


@router.get("/{member_id}", response_model=MemberOut)
async def get_member(member_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> MemberOut:
    return (await members_out(session, [await _load(session, member_id, admin.org_id)]))[0]


@router.patch("/{member_id}", response_model=MemberOut)
async def update_member(
    member_id: uuid.UUID, body: MemberUpdate, admin: CurrentAdmin, session: SessionDep
) -> MemberOut:
    """Partial update. custom_fields are merged; send a key as null to clear it."""
    member = await _load(session, member_id, admin.org_id)
    if member.archived_at:
        raise unprocessable("restore this member before editing")
    data = body.model_dump(exclude_unset=True)
    reject_nulls(data, {"name", "phone", "custom_fields", "wa_opt_in"})
    if "custom_fields" in data:
        defs = await _field_defs(session, admin.org_id)
        data["custom_fields"] = clean_custom_fields(
            defs, data["custom_fields"], existing=member.custom_fields
        )
    for key, value in data.items():
        setattr(member, key, value)
    await session.commit()
    return (await members_out(session, [await _load(session, member_id, admin.org_id)]))[0]


@router.delete("/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_member(
    member_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> Response:
    """Archive (soft delete): payment history is kept; the member leaves all groups."""
    member = await _load(session, member_id, admin.org_id)
    if member.archived_at is None:
        member.archived_at = utc_now()
        today = today_ist()
        for enrollment in member.enrollments:
            if enrollment.active:
                enrollment.active = False
                enrollment.left_on = today
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{member_id}/restore", response_model=MemberOut)
async def restore_member(
    member_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> MemberOut:
    """Un-archive. Group memberships are not restored automatically."""
    member = await _load(session, member_id, admin.org_id)
    member.archived_at = None
    await session.commit()
    return (await members_out(session, [await _load(session, member_id, admin.org_id)]))[0]
