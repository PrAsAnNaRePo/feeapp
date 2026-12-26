"""Due generation: turns fee plans + enrollments into concrete dues.

Rules
- Recurring (monthly / quarterly / yearly): periods are anchored to the first day
  of the group's start month. A due is created for every period that has started
  (period_start <= today) and overlaps the member's time in the group. Past
  periods are back-filled, so a member enrolled "from 1 April" owes April too.
- The first period, when the member joins mid-period, follows group.join_policy:
  full = whole amount, prorated = by calendar days remaining, next_cycle = skip it.
- One-time (no installments): a single due on the joining date.
- Installment plan: every installment is created at enrollment.
- Attendance-based groups are billed when a cycle is closed (not here).
- Archived groups are skipped. Dues already issued are never modified.
- GST-exclusive branches: plan amounts are pre-tax; dues store amount + 18%.

Idempotent: every generated due has a billing_key unique per enrollment, so the
nightly job and the on-enrollment call can both run safely.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Branch, Due, Enrollment, FeePlan, Group
from app.models.enums import (
    BillingType,
    DueSource,
    DueStatus,
    InstallmentDueRule,
    JoinPolicy,
    Recurrence,
)
from app.services.common import in_pause, not_suspended
from app.services.money import priced_for_branch

_STEP_MONTHS = {Recurrence.MONTHLY: 1, Recurrence.QUARTERLY: 3, Recurrence.YEARLY: 12}
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def add_months(d: date, months: int) -> date:
    """First-of-month arithmetic only (all period anchors are on day 1)."""
    total = d.year * 12 + (d.month - 1) + months
    return date(total // 12, total % 12 + 1, 1)


def _month_label(d: date) -> str:
    return f"{_MONTHS[d.month - 1]} {d.year}"


def period_label(start: date, end: date) -> str:
    if (start.year, start.month) == (end.year, end.month):
        return _month_label(start)
    if start.year == end.year:
        return f"{_MONTHS[start.month - 1]}-{_MONTHS[end.month - 1]} {start.year}"
    return f"{_month_label(start)} - {_month_label(end)}"


@dataclass(frozen=True)
class PlannedDue:
    billing_key: str
    source: DueSource
    title: str
    amount_paise: int
    due_date: date
    period_start: date | None = None
    period_end: date | None = None
    installment_seq: int | None = None


def _prorate(amount: int, period_start: date, period_end: date, from_day: date) -> int:
    days = (period_end - period_start).days + 1
    remaining = (period_end - from_day).days + 1
    value = Decimal(amount) * remaining / days
    return max(1, int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP)))


def plan_recurring(
    group: Group, plan: FeePlan, enrollment: Enrollment, today: date
) -> list[PlannedDue]:
    assert plan.recurrence in _STEP_MONTHS and plan.amount_paise and plan.due_day
    step = _STEP_MONTHS[plan.recurrence]
    amount = enrollment.fee_override_paise or plan.amount_paise
    starts_on = enrollment.joined_on
    # Nothing is billed for periods starting after either of these.
    last_day = min(d for d in (today, enrollment.left_on) if d is not None)
    if starts_on > last_day:
        return []

    planned: list[PlannedDue] = []
    # Cycles line up with the group's (hidden) start month. Step to the cycle holding the
    # joining date, backwards too, so a join dated before the group existed bills from then.
    anchor = group.start_date.replace(day=1)
    months = (starts_on.year - anchor.year) * 12 + starts_on.month - anchor.month
    period_start = add_months(anchor, months // step * step)
    # Periods that started while the group or this member was switched off are never billed.
    paused = group.pauses + enrollment.pauses
    while period_start <= last_day:
        period_end = add_months(period_start, step) - timedelta(days=1)
        if in_pause(paused, period_start):
            period_start = add_months(period_start, step)
            continue
        if period_end >= starts_on:
            joined_mid_period = starts_on > period_start
            this_amount = amount
            if joined_mid_period and group.join_policy == JoinPolicy.NEXT_CYCLE:
                period_start = add_months(period_start, step)
                continue
            if joined_mid_period and group.join_policy == JoinPolicy.PRORATED:
                this_amount = _prorate(amount, period_start, period_end, starts_on)
            due_date = min(period_start.replace(day=plan.due_day), period_end)
            if due_date < starts_on:  # joined after this period's due day
                due_date = starts_on
            planned.append(
                PlannedDue(
                    billing_key=f"p:{period_start.isoformat()}",
                    source=DueSource.RECURRING,
                    title=f"{group.name} · {period_label(period_start, period_end)}",
                    amount_paise=this_amount,
                    due_date=due_date,
                    period_start=period_start,
                    period_end=period_end,
                )
            )
        period_start = add_months(period_start, step)
    return planned


def plan_one_time(group: Group, plan: FeePlan, enrollment: Enrollment) -> list[PlannedDue]:
    assert plan.amount_paise
    joined = enrollment.joined_on
    if plan.installments_enabled:
        out = []
        for inst in plan.installments:
            match inst.due_rule:
                case InstallmentDueRule.ON_JOIN:
                    due_date = joined
                case InstallmentDueRule.FIXED_DATE:
                    due_date = max(inst.due_date, joined)  # type: ignore[type-var]
                case InstallmentDueRule.OFFSET_DAYS:
                    due_date = joined + timedelta(days=inst.offset_days or 0)
            out.append(
                PlannedDue(
                    billing_key=f"i:{inst.seq}",
                    source=DueSource.INSTALLMENT,
                    title=f"{group.name} · {inst.label}",
                    amount_paise=inst.amount_paise,
                    due_date=due_date,
                    installment_seq=inst.seq,
                )
            )
        return out
    return [
        PlannedDue(
            billing_key="once",
            source=DueSource.ONE_TIME,
            title=group.name,
            amount_paise=enrollment.fee_override_paise or plan.amount_paise,
            due_date=joined,
        )
    ]


def plan_dues(enrollment: Enrollment, today: date) -> list[PlannedDue]:
    group = enrollment.group
    plan = group.fee_plan
    if group.inactive_since or group.billing_type != BillingType.FIXED:
        return []
    if plan.recurrence == Recurrence.ONE_TIME:
        return plan_one_time(group, plan, enrollment)
    return plan_recurring(group, plan, enrollment, today)


async def generate_dues(
    session: AsyncSession,
    today: date,
    *,
    org_id: uuid.UUID | None = None,
    enrollment_ids: list[uuid.UUID] | None = None,
) -> int:
    """Create any missing dues. Returns how many were created. Caller commits."""
    stmt = (
        select(Enrollment)
        .join(Group, Group.id == Enrollment.group_id)
        .where(
            Group.inactive_since.is_(None),
            Group.billing_type == BillingType.FIXED,
            not_suspended(Enrollment.org_id),
        )
        .options(
            selectinload(Enrollment.group)
            .selectinload(Group.fee_plan)
            .selectinload(FeePlan.installments)
        )
    )
    if org_id:
        stmt = stmt.where(Enrollment.org_id == org_id)
    if enrollment_ids is not None:
        if not enrollment_ids:
            return 0
        stmt = stmt.where(Enrollment.id.in_(enrollment_ids))
    enrollments = list((await session.scalars(stmt)).all())
    if not enrollments:
        return 0

    branches = {
        b.id: b
        for b in (
            await session.scalars(
                select(Branch).where(Branch.id.in_({e.group.branch_id for e in enrollments}))
            )
        ).all()
    }
    existing: dict[uuid.UUID, set[str]] = {}
    rows = await session.execute(
        select(Due.enrollment_id, Due.billing_key).where(
            Due.enrollment_id.in_([e.id for e in enrollments])
        )
    )
    for enrollment_id, key in rows.all():
        existing.setdefault(enrollment_id, set()).add(key)

    created = 0
    for enrollment in enrollments:
        have = existing.get(enrollment.id, set())
        new = [p for p in plan_dues(enrollment, today) if p.billing_key not in have]
        if not new:
            continue
        try:
            async with session.begin_nested():  # a concurrent run may have won; skip it
                session.add_all(
                    Due(
                        org_id=enrollment.org_id,
                        branch_id=enrollment.group.branch_id,
                        member_id=enrollment.member_id,
                        enrollment_id=enrollment.id,
                        group_id=enrollment.group_id,
                        billing_key=p.billing_key,
                        source=p.source,
                        title=p.title,
                        period_start=p.period_start,
                        period_end=p.period_end,
                        installment_seq=p.installment_seq,
                        amount_paise=priced_for_branch(
                            p.amount_paise, branches[enrollment.group.branch_id]
                        ),
                        due_date=p.due_date,
                        status=DueStatus.PENDING,
                    )
                    for p in new
                )
            created += len(new)
        except IntegrityError:
            continue
    return created
