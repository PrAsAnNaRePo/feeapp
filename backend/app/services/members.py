import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Due, Member
from app.models.enums import DueStatus
from app.schemas.member import MemberGroupRef, MemberOut


async def money_totals(
    session: AsyncSession, member_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    """member_id -> (total outstanding, total collected), ignoring cancelled dues."""
    if not member_ids:
        return {}
    rows = await session.execute(
        select(
            Due.member_id,
            func.sum(Due.amount_paise - Due.paid_paise),
            func.sum(Due.paid_paise),
        )
        .where(Due.member_id.in_(member_ids), Due.status != DueStatus.CANCELLED)
        .group_by(Due.member_id)
    )
    return {mid: (int(due or 0), int(paid or 0)) for mid, due, paid in rows.all()}


def member_out(member: Member, totals: tuple[int, int] = (0, 0)) -> MemberOut:
    """Requires member.enrollments and enrollment.group to be eager-loaded."""
    groups = sorted(
        (MemberGroupRef(id=e.group.id, name=e.group.name) for e in member.enrollments if e.active),
        key=lambda g: g.name.lower(),
    )
    return MemberOut(
        id=member.id,
        branch_id=member.branch_id,
        name=member.name,
        phone=member.phone,
        guardian_name=member.guardian_name,
        guardian_phone=member.guardian_phone,
        email=member.email,
        custom_fields=member.custom_fields,
        wa_opt_in=member.wa_opt_in,
        groups=groups,
        total_due_paise=totals[0],
        total_collected_paise=totals[1],
        archived_at=member.archived_at,
        created_at=member.created_at,
    )


async def members_out(session: AsyncSession, members: list[Member]) -> list[MemberOut]:
    totals = await money_totals(session, [m.id for m in members])
    return [member_out(m, totals.get(m.id, (0, 0))) for m in members]
