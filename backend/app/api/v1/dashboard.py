import uuid
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Due, Group, Organization, Payment
from app.models.enums import DueStatus
from app.schemas.billing import (
    DashboardOut,
    DashboardTotals,
    Granularity,
    GroupPerformance,
    Ref,
    TrendPoint,
)
from app.services.billing import add_months
from app.services.common import get_owned, today_ist, unprocessable
from app.services.groups import active_member_counts

router = APIRouter(tags=["dashboard"])

_UNPAID = (DueStatus.PENDING, DueStatus.PARTIAL)


_MAX_POINTS = 120  # a readable chart; the app only offers views well under this


def _bucket(d: date, by: Granularity) -> date:
    if by == "day":
        return d
    if by == "week":
        return d - timedelta(days=d.weekday())
    return d.replace(day=1)


def _next(d: date, by: Granularity) -> date:
    if by == "month":
        return add_months(d, 1)
    return d + timedelta(days=1 if by == "day" else 7)


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    range_from: date | None = None,
    range_to: date | None = None,
    by: Granularity = "month",
) -> DashboardOut:
    """Totals for a date range (default: this month so far), a billed / collected / payers
    trend over that range by day, week or month, and per-group performance. Outstanding
    counts what is still unpaid on dues that fall inside the range. Omit branch_id for all
    branches; give group_id for one group's own figures (its group page)."""
    today = today_ist()
    range_to = range_to or today
    range_from = range_from or range_to.replace(day=1)
    if range_from > range_to:
        raise unprocessable("range_from must be on or before range_to")

    group = await get_owned(session, Group, group_id, admin.org_id, "group") if group_id else None

    def scoped(stmt, model):
        stmt = stmt.where(model.org_id == admin.org_id)
        if branch_id:
            stmt = stmt.where(model.branch_id == branch_id)
        if group:  # payment queries all join Due
            stmt = stmt.where((Group.id if model is Group else Due.group_id) == group.id)
        return stmt

    # Row-level fetch + Python grouping keeps this portable across SQLite/Postgres.
    # shortcut: fine for a center's volume; move to SQL date_trunc grouping if it gets slow.
    payments = (
        await session.execute(
            scoped(
                select(
                    Payment.paid_on,
                    Payment.amount_paise,
                    Due.group_id,
                    Due.member_id,
                    Due.payer_phone,
                )
                .join(Due, Due.id == Payment.due_id)
                .where(Payment.paid_on.between(range_from, range_to)),
                Payment,
            )
        )
    ).all()
    dues = (
        await session.execute(
            scoped(
                select(Due.due_date, Due.amount_paise, Due.group_id).where(
                    Due.status != DueStatus.CANCELLED,
                    Due.due_date.between(range_from, range_to),
                ),
                Due,
            )
        )
    ).all()

    # A wide range (e.g. "all time") starts the trend at the center's first activity,
    # not decades of empty buckets.
    start = group or await session.get(Organization, admin.org_id)
    org_start = start.created_at.date()
    earliest = [
        await session.scalar(
            scoped(select(func.min(Payment.paid_on)).join(Due, Due.id == Payment.due_id), Payment)
        ),
        await session.scalar(scoped(select(func.min(Due.due_date)), Due)),
    ]
    first = min([org_start, *(d for d in earliest if d)])
    series_start = _bucket(max(range_from, first), by)
    buckets = []
    cursor = series_start
    while cursor <= range_to:
        buckets.append(cursor)
        cursor = _next(cursor, by)
        if len(buckets) > _MAX_POINTS:
            raise unprocessable(f"Too many points for a {by} view; pick a shorter range")

    collected = billed = 0
    trend_billed: dict[date, int] = defaultdict(int)
    trend_collected: dict[date, int] = defaultdict(int)
    trend_payers: dict[date, set[str]] = defaultdict(set)
    group_billed: dict[uuid.UUID, int] = defaultdict(int)
    group_collected: dict[uuid.UUID, int] = defaultdict(int)
    for paid_on, amount, group_id, member_id, payer_phone in payments:
        collected += amount
        trend_collected[_bucket(paid_on, by)] += amount
        trend_payers[_bucket(paid_on, by)].add(str(member_id or payer_phone))
        if group_id:
            group_collected[group_id] += amount
    for due_date, amount, group_id in dues:
        billed += amount
        trend_billed[_bucket(due_date, by)] += amount
        if group_id:
            group_billed[group_id] += amount

    unpaid = Due.amount_paise - Due.paid_paise
    outstanding = await session.scalar(
        scoped(
            select(func.coalesce(func.sum(unpaid), 0)).where(
                Due.status.in_(_UNPAID), Due.due_date.between(range_from, range_to)
            ),
            Due,
        )
    )
    overdue = await session.scalar(
        scoped(
            select(func.coalesce(func.sum(unpaid), 0)).where(
                Due.status.in_(_UNPAID), Due.due_date < today
            ),
            Due,
        )
    )
    group_outstanding = dict(
        (
            await session.execute(
                scoped(
                    select(Due.group_id, func.sum(unpaid))
                    .where(
                        Due.status.in_(_UNPAID),
                        Due.due_date.between(range_from, range_to),
                        Due.group_id.is_not(None),
                    )
                    .group_by(Due.group_id),
                    Due,
                )
            )
        ).all()
    )

    groups = list((await session.scalars(scoped(select(Group), Group).order_by(Group.name))).all())
    counts = await active_member_counts(session, [g.id for g in groups])

    return DashboardOut(
        range_from=range_from,
        range_to=range_to,
        totals=DashboardTotals(
            collected_paise=collected,
            billed_paise=billed,
            outstanding_paise=outstanding or 0,
            overdue_paise=overdue or 0,
        ),
        by=by,
        trend=[
            TrendPoint(
                start=b,
                billed_paise=trend_billed.get(b, 0),
                collected_paise=trend_collected.get(b, 0),
                payers=len(trend_payers.get(b, ())),
            )
            for b in buckets
        ],
        groups=[
            GroupPerformance(
                group=Ref(id=g.id, name=g.name),
                members=counts.get(g.id, 0),
                billed_paise=group_billed.get(g.id, 0),
                collected_paise=group_collected.get(g.id, 0),
                outstanding_paise=int(group_outstanding.get(g.id) or 0),
            )
            for g in groups
        ],
    )
