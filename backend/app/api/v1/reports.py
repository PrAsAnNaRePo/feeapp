"""Branch Reports: collections breakdowns and the defaulters list."""

import uuid
from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Due, Group, Member, Payment
from app.models.enums import DueStatus
from app.services.common import today_ist, unprocessable
from app.services.invoices import MODE_LABELS

router = APIRouter(prefix="/reports", tags=["reports"])


class CollectionRow(BaseModel):
    key: str
    label: str
    amount_paise: int
    payments: int


class CollectionsReport(BaseModel):
    range_from: date
    range_to: date
    group_by: str
    total_paise: int
    rows: list[CollectionRow]


class Defaulter(BaseModel):
    member_id: uuid.UUID | None
    name: str
    phone: str
    guardian_phone: str | None
    overdue_paise: int
    overdue_dues: int
    oldest_due_date: date
    days_overdue: int


@router.get("/collections", response_model=CollectionsReport)
async def collections(
    admin: CurrentAdmin,
    session: SessionDep,
    range_from: date,
    range_to: date,
    group_by: Literal["day", "month", "group", "mode"] = "month",
    branch_id: uuid.UUID | None = None,
) -> CollectionsReport:
    """Money received in a date range, split by day, month, group or payment mode."""
    if range_from > range_to:
        raise unprocessable("range_from must be on or before range_to")
    stmt = (
        select(Payment.paid_on, Payment.amount_paise, Payment.mode, Group.id, Group.name)
        .join(Due, Due.id == Payment.due_id)
        .outerjoin(Group, Group.id == Due.group_id)
        .where(Payment.org_id == admin.org_id, Payment.paid_on.between(range_from, range_to))
    )
    if branch_id:
        stmt = stmt.where(Payment.branch_id == branch_id)

    totals: dict[str, list] = defaultdict(lambda: ["", 0, 0])
    for paid_on, amount, mode, group_id, group_name in (await session.execute(stmt)).all():
        match group_by:
            case "day":
                key, label = paid_on.isoformat(), paid_on.strftime("%d %b %Y")
            case "month":
                key, label = paid_on.strftime("%Y-%m"), paid_on.strftime("%b %Y")
            case "group":
                key = str(group_id) if group_id else "none"
                label = group_name or "Not in a group (instant / events)"
            case _:
                key, label = mode.value, MODE_LABELS[mode]
        row = totals[key]
        row[0], row[1], row[2] = label, row[1] + amount, row[2] + 1

    rows = [
        CollectionRow(key=k, label=v[0], amount_paise=v[1], payments=v[2])
        for k, v in totals.items()
    ]
    rows.sort(key=lambda r: r.key if group_by in ("day", "month") else -r.amount_paise)
    return CollectionsReport(
        range_from=range_from,
        range_to=range_to,
        group_by=group_by,
        total_paise=sum(r.amount_paise for r in rows),
        rows=rows,
    )


@router.get("/defaulters", response_model=list[Defaulter])
async def defaulters(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    min_days_overdue: int = 1,
) -> list[Defaulter]:
    """People with overdue money, biggest amount first."""
    today = today_ist()
    stmt = (
        select(Due, Member)
        .outerjoin(Member, Member.id == Due.member_id)
        .where(
            Due.org_id == admin.org_id,
            Due.status.in_((DueStatus.PENDING, DueStatus.PARTIAL)),
            Due.due_date < today,
        )
    )
    if branch_id:
        stmt = stmt.where(Due.branch_id == branch_id)
    if group_id:
        stmt = stmt.where(Due.group_id == group_id)

    people: dict[str, dict] = {}
    for due, member in (await session.execute(stmt)).all():
        key = str(member.id) if member else f"phone:{due.payer_phone}"
        p = people.setdefault(
            key,
            {
                "member_id": member.id if member else None,
                "name": member.name if member else (due.payer_name or ""),
                "phone": member.phone if member else (due.payer_phone or ""),
                "guardian_phone": member.guardian_phone if member else None,
                "overdue_paise": 0,
                "overdue_dues": 0,
                "oldest_due_date": due.due_date,
            },
        )
        p["overdue_paise"] += due.amount_paise - due.paid_paise
        p["overdue_dues"] += 1
        p["oldest_due_date"] = min(p["oldest_due_date"], due.due_date)

    out = [
        Defaulter(**p, days_overdue=(today - p["oldest_due_date"]).days)
        for p in people.values()
        if (today - p["oldest_due_date"]).days >= min_days_overdue
    ]
    out.sort(key=lambda d: (-d.overdue_paise, d.name.lower()))
    return out
