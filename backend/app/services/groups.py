import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Admin, Enrollment, FeePlan, Group, InstallmentTemplate, ReminderRule
from app.models.enums import BillingType, Role
from app.models.org import teacher_groups
from app.schemas.group import (
    AttendanceFeeIn,
    FeePlanOut,
    FixedFeeIn,
    GroupOut,
    InstallmentOut,
)
from app.services.common import IST, get_owned, not_found, today_ist, unprocessable, utc_now


async def group_for(session: AsyncSession, group_id: uuid.UUID, user: Admin) -> Group:
    """A group of the user's center; a teacher only gets the groups they're given."""
    group = await get_owned(session, Group, group_id, user.org_id, "group")
    if user.role == Role.TEACHER and not await session.scalar(
        select(teacher_groups.c.group_id).where(
            teacher_groups.c.admin_id == user.id, teacher_groups.c.group_id == group_id
        )
    ):
        raise not_found("group")  # same answer as a group that doesn't exist
    return group


def _resolve_installment_amounts(fee: FixedFeeIn) -> list[int]:
    assert fee.installments
    if fee.installments[0].amount_paise is not None:
        return [i.amount_paise for i in fee.installments]  # type: ignore[misc]
    total = Decimal(fee.amount_paise)
    amounts = [
        int((total * i.percent / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))  # type: ignore[operator]
        for i in fee.installments[:-1]
    ]
    amounts.append(fee.amount_paise - sum(amounts))  # last one absorbs rounding
    if any(a <= 0 for a in amounts):
        raise unprocessable("an installment works out to zero; adjust the percentages")
    return amounts


def build_fee_plan(fee: FixedFeeIn | AttendanceFeeIn) -> FeePlan:
    if isinstance(fee, AttendanceFeeIn):
        return FeePlan(rate_per_class_paise=fee.rate_per_class_paise, cycle=fee.cycle)

    plan = FeePlan(
        amount_paise=fee.amount_paise,
        recurrence=fee.recurrence,
        due_day=fee.due_day,
        installments_enabled=fee.installments is not None,
    )
    if fee.installments:
        amounts = _resolve_installment_amounts(fee)
        plan.installments = [
            InstallmentTemplate(
                seq=seq,
                label=inst.label,
                amount_paise=amount,
                due_rule=inst.due_rule,
                due_date=inst.due_date,
                offset_days=inst.offset_days,
            )
            for seq, (inst, amount) in enumerate(zip(fee.installments, amounts, strict=True), 1)
        ]
    else:
        plan.installments = []
    return plan


def fee_matches_group(fee: FixedFeeIn | AttendanceFeeIn, group: Group) -> bool:
    return BillingType(fee.type) == group.billing_type


async def active_member_counts(
    session: AsyncSession, group_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not group_ids:
        return {}
    rows = await session.execute(
        select(Enrollment.group_id, func.count())
        .where(Enrollment.group_id.in_(group_ids), Enrollment.active.is_(True))
        .group_by(Enrollment.group_id)
    )
    return {gid: count for gid, count in rows.all()}


def set_active(group: Group, active: bool) -> None:
    """Switch a group off (pause) or back on. Switching on records the finished pause, so
    the periods that started while it was off are never billed."""
    if not active and group.inactive_since is None:
        group.inactive_since = utc_now()
    elif active and group.inactive_since is not None:
        since = group.inactive_since.astimezone(IST).date()
        group.pauses = [*group.pauses, [since.isoformat(), today_ist().isoformat()]]
        group.inactive_since = None


def set_reminders(group: Group, days: list[int]) -> None:
    """Make the group's reminder days exactly `days`. Days that stay keep their rule, so
    "already reminded for this fee" still holds for them."""
    for rule in list(group.reminder_rules):
        if rule.day not in days:
            group.reminder_rules.remove(rule)
    have = {r.day for r in group.reminder_rules}
    group.reminder_rules.extend(
        ReminderRule(org_id=group.org_id, branch_id=group.branch_id, day=d)
        for d in days
        if d not in have
    )


def group_out(group: Group, member_count: int) -> GroupOut:
    plan = group.fee_plan
    return GroupOut(
        id=group.id,
        branch_id=group.branch_id,
        name=group.name,
        billing_type=group.billing_type,
        working_days=group.working_days,
        attendance_enabled=group.attendance_enabled,
        join_policy=group.join_policy,
        reminders=sorted(r.day for r in group.reminder_rules),
        fee=FeePlanOut(
            amount_paise=plan.amount_paise,
            recurrence=plan.recurrence,
            due_day=plan.due_day,
            rate_per_class_paise=plan.rate_per_class_paise,
            cycle=plan.cycle,
            installments_enabled=plan.installments_enabled,
            installments=[InstallmentOut.model_validate(i) for i in plan.installments],
        ),
        member_count=member_count,
        active=group.inactive_since is None,
        created_at=group.created_at,
    )
