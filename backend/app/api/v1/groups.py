import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch, Due, Enrollment, FeePlan, Group, Member
from app.models.enums import BillingType, DueStatus
from app.schemas.group import (
    EnrolledMember,
    EnrollIn,
    EnrollmentOut,
    EnrollmentUpdate,
    FeeIn,
    GroupCreate,
    GroupMemberOut,
    GroupOut,
    GroupUpdate,
)
from app.services.billing import generate_dues
from app.services.common import (
    conflict,
    get_owned,
    not_found,
    reject_nulls,
    today_ist,
    unprocessable,
)
from app.services.groups import (
    active_member_counts,
    build_fee_plan,
    fee_matches_group,
    group_out,
    set_active,
    set_reminders,
)

router = APIRouter(prefix="/groups", tags=["groups"])

_WITH_FEE = (
    selectinload(Group.fee_plan).selectinload(FeePlan.installments),
    selectinload(Group.reminder_rules),
)


async def _load(session: SessionDep, group_id: uuid.UUID, org_id: uuid.UUID) -> Group:
    group = await session.scalar(
        select(Group)
        .where(Group.id == group_id, Group.org_id == org_id)
        .options(*_WITH_FEE)
        .execution_options(populate_existing=True)
    )
    if group is None:
        raise not_found("group")
    return group


async def _out(session: SessionDep, group: Group) -> GroupOut:
    counts = await active_member_counts(session, [group.id])
    return group_out(group, counts.get(group.id, 0))


# ---- groups -----------------------------------------------------------------


@router.get("", response_model=list[GroupOut])
async def list_groups(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
) -> list[GroupOut]:
    """Every group, active or not (inactive ones are paused, not gone)."""
    stmt = select(Group).where(Group.org_id == admin.org_id).options(*_WITH_FEE)
    if branch_id:
        stmt = stmt.where(Group.branch_id == branch_id)
    groups = list((await session.scalars(stmt.order_by(Group.name))).all())
    counts = await active_member_counts(session, [g.id for g in groups])
    return [group_out(g, counts.get(g.id, 0)) for g in groups]


@router.post("", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
async def create_group(body: GroupCreate, admin: CurrentAdmin, session: SessionDep) -> GroupOut:
    await get_owned(session, Branch, body.branch_id, admin.org_id, "branch")
    group = Group(
        org_id=admin.org_id,
        branch_id=body.branch_id,
        name=body.name,
        billing_type=body.billing_type,
        start_date=today_ist(),
        working_days=body.working_days,
        attendance_enabled=body.attendance_enabled,
        join_policy=body.join_policy,
    )
    group.fee_plan = build_fee_plan(body.fee)
    group.reminder_rules = []
    set_reminders(group, body.reminders)
    session.add(group)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict("a group with this name already exists in this branch") from None
    return await _out(session, await _load(session, group.id, admin.org_id))


@router.get("/{group_id}", response_model=GroupOut)
async def get_group(group_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> GroupOut:
    return await _out(session, await _load(session, group_id, admin.org_id))


@router.patch("/{group_id}", response_model=GroupOut)
async def update_group(
    group_id: uuid.UUID, body: GroupUpdate, admin: CurrentAdmin, session: SessionDep
) -> GroupOut:
    group = await _load(session, group_id, admin.org_id)
    data = body.model_dump(exclude_unset=True)
    reject_nulls(
        data, {"name", "working_days", "attendance_enabled", "join_policy", "reminders", "active"}
    )
    if "reminders" in data:
        set_reminders(group, data.pop("reminders"))
    if "active" in data:
        set_active(group, data.pop("active"))
    for key, value in data.items():
        setattr(group, key, value)

    if group.billing_type == BillingType.ATTENDANCE and not group.attendance_enabled:
        raise unprocessable("attendance can't be turned off for attendance-billed groups")
    if group.attendance_enabled and not group.working_days:
        raise unprocessable("pick at least one working day when attendance is enabled")
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict("a group with this name already exists in this branch") from None
    return await _out(session, await _load(session, group_id, admin.org_id))


@router.put("/{group_id}/fee", response_model=GroupOut)
async def replace_fee(
    group_id: uuid.UUID, fee: FeeIn, admin: CurrentAdmin, session: SessionDep
) -> GroupOut:
    """Replace the fee plan. Billing type (fixed vs attendance) must stay the same.

    Applies to dues generated from now on; already-issued dues are not changed.
    """
    group = await _load(session, group_id, admin.org_id)
    if not fee_matches_group(fee, group):
        raise unprocessable(f"this group is billed as '{group.billing_type}'; fee type must match")
    # Delete then insert in two flushes: fee_plans.group_id is unique.
    await session.delete(group.fee_plan)
    await session.flush()
    group.fee_plan = build_fee_plan(fee)
    await session.commit()
    return await _out(session, await _load(session, group_id, admin.org_id))


# ---- enrollments ------------------------------------------------------------


def _enrollment_out(e: Enrollment) -> EnrollmentOut:
    return EnrollmentOut(
        id=e.id,
        member=EnrolledMember(id=e.member.id, name=e.member.name, phone=e.member.phone),
        joined_on=e.joined_on,
        left_on=e.left_on,
        fee_override_paise=e.fee_override_paise,
        active=e.active,
    )


class EnrollResult(BaseModel):
    enrolled: list[EnrollmentOut]
    already_enrolled: list[uuid.UUID]


@router.get("/{group_id}/members", response_model=list[GroupMemberOut])
async def list_group_members(
    group_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> list[GroupMemberOut]:
    """One row per member, active or frozen (archived members are left out)."""
    await get_owned(session, Group, group_id, admin.org_id, "group")
    rows = await session.scalars(
        select(Enrollment)
        .join(Member, Member.id == Enrollment.member_id)
        .where(
            Enrollment.group_id == group_id,
            Enrollment.org_id == admin.org_id,
            Member.archived_at.is_(None),
        )
        .options(selectinload(Enrollment.member))
        .order_by(Enrollment.active.desc(), Enrollment.joined_on.desc())
    )
    latest: dict[uuid.UUID, Enrollment] = {}
    for e in rows.all():  # the active one, else the most recent
        latest.setdefault(e.member_id, e)
    owed = dict(
        (
            await session.execute(
                select(Due.member_id, func.sum(Due.amount_paise - Due.paid_paise))
                .where(
                    Due.group_id == group_id,
                    Due.status.in_((DueStatus.PENDING, DueStatus.PARTIAL)),
                )
                .group_by(Due.member_id)
            )
        ).all()
    )
    return [
        GroupMemberOut(**_enrollment_out(e).model_dump(), owed_paise=owed.get(e.member_id) or 0)
        for e in sorted(latest.values(), key=lambda e: e.member.name)
    ]


@router.post(
    "/{group_id}/members", response_model=EnrollResult, status_code=status.HTTP_201_CREATED
)
async def enroll_members(
    group_id: uuid.UUID, body: EnrollIn, admin: CurrentAdmin, session: SessionDep
) -> EnrollResult:
    group = await get_owned(session, Group, group_id, admin.org_id, "group")
    if group.inactive_since:
        raise unprocessable("this group is inactive; switch it on to add members")
    joined_on = body.joined_on or today_ist()

    member_ids = list(dict.fromkeys(body.member_ids))  # dedupe, keep order
    members = {
        m.id: m
        for m in (
            await session.scalars(
                select(Member).where(Member.id.in_(member_ids), Member.org_id == admin.org_id)
            )
        ).all()
    }
    missing = [str(mid) for mid in member_ids if mid not in members]
    if missing:
        raise unprocessable(f"members not found: {', '.join(missing)}")
    if any(m.archived_at for m in members.values()):
        raise unprocessable("archived members can't be added to a group")
    if any(m.branch_id != group.branch_id for m in members.values()):
        raise unprocessable("members must belong to the same branch as the group")

    already = set(
        (
            await session.scalars(
                # Frozen members count too: they're switched back on, not added twice.
                select(Enrollment.member_id).where(
                    Enrollment.group_id == group.id,
                    Enrollment.member_id.in_(member_ids),
                )
            )
        ).all()
    )
    new = [
        Enrollment(
            org_id=admin.org_id,
            member_id=mid,
            group_id=group.id,
            joined_on=joined_on,
            fee_override_paise=body.fee_override_paise,
        )
        for mid in member_ids
        if mid not in already
    ]
    session.add_all(new)
    try:
        await session.commit()
    except IntegrityError:  # concurrent enroll of the same member
        await session.rollback()
        raise conflict("some members were enrolled at the same time; please retry") from None

    # Bill immediately (first month / installments) instead of waiting for the nightly run.
    await generate_dues(session, today_ist(), enrollment_ids=[e.id for e in new])
    await session.commit()

    for e in new:
        e.member = members[e.member_id]
    return EnrollResult(
        enrolled=[_enrollment_out(e) for e in new],
        already_enrolled=[mid for mid in member_ids if mid in already],
    )


@router.patch("/{group_id}/members/{member_id}", response_model=EnrollmentOut)
async def set_member_active(
    group_id: uuid.UUID,
    member_id: uuid.UUID,
    body: EnrollmentUpdate,
    admin: CurrentAdmin,
    session: SessionDep,
) -> EnrollmentOut:
    """Freeze a member in this group (active=false) or switch them back on. Frozen: no new
    fees, no automatic messages, no attendance; their history stays. Switching back on
    records the freeze so the periods that started during it are never billed."""
    enrollment = await session.scalar(
        select(Enrollment)
        .where(
            Enrollment.group_id == group_id,
            Enrollment.member_id == member_id,
            Enrollment.org_id == admin.org_id,
        )
        .options(selectinload(Enrollment.member))
        .order_by(Enrollment.active.desc(), Enrollment.joined_on.desc())
        .limit(1)
    )
    if enrollment is None:
        raise not_found("enrollment")
    today = today_ist()
    if body.active and not enrollment.active:
        if enrollment.member.archived_at:
            raise unprocessable("this member is archived; restore them first")
        if enrollment.left_on:
            off = [enrollment.left_on.isoformat(), today.isoformat()]
            enrollment.pauses = [*enrollment.pauses, off]
        enrollment.left_on = None
        enrollment.active = True
    elif not body.active and enrollment.active:
        enrollment.active = False
        enrollment.left_on = today
    await session.commit()
    if enrollment.active:  # bill the current period if it started before the freeze ended
        await generate_dues(session, today, enrollment_ids=[enrollment.id])
        await session.commit()
    return _enrollment_out(enrollment)
