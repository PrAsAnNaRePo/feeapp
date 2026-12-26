"""What a center spends: its expense list, the categories it files them under, and the
expense dashboard's figures. Owners only; no approvals, no receipts."""

import uuid
from collections import defaultdict
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import AfterValidator, StringConstraints
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch, Expense, ExpenseCategory
from app.schemas.billing import Ref
from app.schemas.common import Page, PositivePaise, Schema
from app.services.billing import add_months
from app.services.common import conflict, get_owned, reject_nulls, today_ist, unprocessable

router = APIRouter(tags=["expenses"])

CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
# Blank means no description.
Description = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=1000),
    AfterValidator(lambda v: v or None),
]


# ---- categories ---------------------------------------------------------------


class CategoryIn(Schema):
    name: CategoryName


class CategoryOut(Schema):
    id: uuid.UUID
    name: str
    expenses: int  # how many expenses use it; one in use can't be removed


async def _categories(session: SessionDep, org_id: uuid.UUID) -> list[CategoryOut]:
    used = (
        select(func.count())
        .where(Expense.category_id == ExpenseCategory.id)
        .correlate(ExpenseCategory)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(ExpenseCategory, used)
        .where(ExpenseCategory.org_id == org_id)
        .order_by(func.lower(ExpenseCategory.name))
    )
    return [CategoryOut(id=c.id, name=c.name, expenses=n) for c, n in rows.all()]


def _taken(name: str):
    return conflict(f"there's already a category called '{name}'")


@router.get("/expense-categories", response_model=list[CategoryOut])
async def list_categories(admin: CurrentAdmin, session: SessionDep) -> list[CategoryOut]:
    return await _categories(session, admin.org_id)


@router.post("/expense-categories", response_model=list[CategoryOut], status_code=201)
async def create_category(
    body: CategoryIn, admin: CurrentAdmin, session: SessionDep
) -> list[CategoryOut]:
    session.add(ExpenseCategory(org_id=admin.org_id, name=body.name))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise _taken(body.name) from None
    return await _categories(session, admin.org_id)


@router.patch("/expense-categories/{category_id}", response_model=list[CategoryOut])
async def rename_category(
    category_id: uuid.UUID, body: CategoryIn, admin: CurrentAdmin, session: SessionDep
) -> list[CategoryOut]:
    cat = await get_owned(session, ExpenseCategory, category_id, admin.org_id, "category")
    cat.name = body.name
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise _taken(body.name) from None
    return await _categories(session, admin.org_id)


@router.delete("/expense-categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> Response:
    cat = await get_owned(session, ExpenseCategory, category_id, admin.org_id, "category")
    used = await session.scalar(select(func.count()).where(Expense.category_id == cat.id))
    if used:
        raise unprocessable(
            f"{used} expense{'s' if used != 1 else ''} use this category. "
            "Move them to another category first, or rename it instead."
        )
    await session.delete(cat)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- expenses -----------------------------------------------------------------


class ExpenseIn(Schema):
    title: Title
    amount_paise: PositivePaise
    spent_on: date
    branch_id: uuid.UUID
    category_id: uuid.UUID
    description: Description | None = None


class ExpenseUpdate(Schema):
    title: Title | None = None
    amount_paise: PositivePaise | None = None
    spent_on: date | None = None
    branch_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    description: Description | None = None  # null clears it


class ExpenseOut(Schema):
    id: uuid.UUID
    title: str
    amount_paise: int
    spent_on: date
    description: str | None
    branch: Ref
    category: Ref


class ExpensePage(Page[ExpenseOut]):
    total_paise: int  # of every expense matching the filters, not just this page


async def _check_refs(session: SessionDep, org_id: uuid.UUID, data: dict) -> None:
    if data.get("branch_id"):
        await get_owned(session, Branch, data["branch_id"], org_id, "branch")
    if data.get("category_id"):
        await get_owned(session, ExpenseCategory, data["category_id"], org_id, "category")
    if data.get("spent_on") and data["spent_on"] > today_ist():
        raise unprocessable("an expense can't be dated in the future")


async def _out(session: SessionDep, expense_id: uuid.UUID) -> ExpenseOut:
    row = (
        await session.execute(
            select(Expense, Branch.name)
            .join(Branch, Branch.id == Expense.branch_id)
            .where(Expense.id == expense_id)
            .options(selectinload(Expense.category))
        )
    ).one()
    return _expense_out(*row)


def _expense_out(e: Expense, branch_name: str) -> ExpenseOut:
    return ExpenseOut(
        id=e.id,
        title=e.title,
        amount_paise=e.amount_paise,
        spent_on=e.spent_on,
        description=e.description,
        branch=Ref(id=e.branch_id, name=branch_name),
        category=Ref(id=e.category.id, name=e.category.name),
    )


def _range(range_from: date | None, range_to: date | None) -> tuple[date, date]:
    """Default: this month so far. The app sends 2000-01-01 for "all time"."""
    end = range_to or today_ist()
    start = range_from or end.replace(day=1)
    if start > end:
        raise unprocessable("range_from must be on or before range_to")
    return start, end


@router.get("/expenses", response_model=ExpensePage)
async def list_expenses(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    range_from: date | None = None,
    range_to: date | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> ExpensePage:
    """Newest first. Search matches the title or description."""
    start, end = _range(range_from, range_to)
    where = [Expense.org_id == admin.org_id, Expense.spent_on.between(start, end)]
    if branch_id:
        where.append(Expense.branch_id == branch_id)
    if category_id:
        where.append(Expense.category_id == category_id)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        where.append(
            or_(func.lower(Expense.title).like(like), func.lower(Expense.description).like(like))
        )
    count, total_paise = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Expense.amount_paise), 0)).where(*where)
        )
    ).one()
    rows = await session.execute(
        select(Expense, Branch.name)
        .join(Branch, Branch.id == Expense.branch_id)
        .where(*where)
        .options(selectinload(Expense.category))
        .order_by(Expense.spent_on.desc(), Expense.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return ExpensePage(
        items=[_expense_out(e, b) for e, b in rows.all()],
        total=count,
        page=page,
        page_size=page_size,
        total_paise=total_paise,
    )


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
async def create_expense(body: ExpenseIn, admin: CurrentAdmin, session: SessionDep) -> ExpenseOut:
    await _check_refs(session, admin.org_id, body.model_dump())
    expense = Expense(org_id=admin.org_id, created_by_id=admin.id, **body.model_dump())
    session.add(expense)
    await session.commit()
    return await _out(session, expense.id)


@router.patch("/expenses/{expense_id}", response_model=ExpenseOut)
async def update_expense(
    expense_id: uuid.UUID, body: ExpenseUpdate, admin: CurrentAdmin, session: SessionDep
) -> ExpenseOut:
    expense = await get_owned(session, Expense, expense_id, admin.org_id, "expense")
    data = body.model_dump(exclude_unset=True)
    reject_nulls(data, {"title", "amount_paise", "spent_on", "branch_id", "category_id"})
    await _check_refs(session, admin.org_id, data)
    for key, value in data.items():
        setattr(expense, key, value)
    await session.commit()
    return await _out(session, expense.id)


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_expense(
    expense_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> Response:
    expense = await get_owned(session, Expense, expense_id, admin.org_id, "expense")
    await session.delete(expense)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- dashboard ----------------------------------------------------------------


class Share(Schema):
    id: uuid.UUID
    name: str
    amount_paise: int
    count: int


class MonthSpend(Schema):
    month: date  # first of the month
    amount_paise: int
    count: int


class ExpenseSummary(Schema):
    range_from: date
    range_to: date
    total_paise: int
    count: int
    categories: list[Share]  # biggest first; only categories with spending
    branches: list[Share]  # biggest first; only branches with spending
    months: list[MonthSpend]  # newest first, from the first expense in the range


@router.get("/expenses/summary", response_model=ExpenseSummary)
async def expense_summary(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    range_from: date | None = None,
    range_to: date | None = None,
) -> ExpenseSummary:
    start, end = _range(range_from, range_to)
    stmt = (
        select(
            Expense.spent_on,
            Expense.amount_paise,
            ExpenseCategory.id,
            ExpenseCategory.name,
            Branch.id,
            Branch.name,
        )
        .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
        .join(Branch, Branch.id == Expense.branch_id)
        .where(Expense.org_id == admin.org_id, Expense.spent_on.between(start, end))
    )
    if branch_id:
        stmt = stmt.where(Expense.branch_id == branch_id)
    # Row-level fetch + Python grouping, like the fees dashboard.
    # shortcut: fine for a center's volume; move to SQL GROUP BY if it gets slow.
    rows = (await session.execute(stmt)).all()

    cats: dict[uuid.UUID, Share] = {}
    branches: dict[uuid.UUID, Share] = {}
    months: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    for spent_on, amount, cid, cname, bid, bname in rows:
        for bucket, key, name in ((cats, cid, cname), (branches, bid, bname)):
            share = bucket.setdefault(key, Share(id=key, name=name, amount_paise=0, count=0))
            share.amount_paise += amount
            share.count += 1
        m = months[spent_on.replace(day=1)]
        m[0] += amount
        m[1] += 1

    month_list = []
    if rows:
        cursor = max(start.replace(day=1), min(r[0] for r in rows).replace(day=1))
        while cursor <= end:
            amount, count = months.get(cursor, (0, 0))
            month_list.append(MonthSpend(month=cursor, amount_paise=amount, count=count))
            cursor = add_months(cursor, 1)

    def biggest(shares: dict[uuid.UUID, Share]) -> list[Share]:
        return sorted(shares.values(), key=lambda s: (-s.amount_paise, s.name.lower()))

    return ExpenseSummary(
        range_from=start,
        range_to=end,
        total_paise=sum(r[1] for r in rows),
        count=len(rows),
        categories=biggest(cats),
        branches=biggest(branches),
        months=month_list[::-1],
    )
