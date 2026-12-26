"""The platform owner's console: create centers, record what they pay us by hand, suspend
them, and see how each one uses FeeLink. Also the center's own read of its subscription."""

import calendar
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import EmailStr, Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.core.deps import CurrentAdmin, CurrentPlatformAdmin, SessionDep
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_platform_token,
    hash_password,
    verify_password,
)
from app.models import (
    Admin,
    Branch,
    ClassSession,
    Due,
    Expense,
    ExpenseCategory,
    Group,
    Member,
    NotificationLog,
    Organization,
    Payment,
    PlatformAdmin,
    SubscriptionPayment,
)
from app.models.enums import (
    DueStatus,
    NotificationStatus,
    OrgStatus,
    PaymentMode,
    Role,
    SessionStatus,
)
from app.models.expense import DEFAULT_EXPENSE_CATEGORIES
from app.schemas.billing import OfflineMode
from app.schemas.common import IndianMobile, Name, Paise, PositivePaise, Schema
from app.services.billing import add_months
from app.services.common import (
    IST,
    conflict,
    not_found,
    random_suffix,
    slugify,
    today_ist,
    unprocessable,
    utc_now,
)

router = APIRouter(tags=["platform"])

SubStatus = Literal["active", "overdue", "suspended"]
Password = Annotated[str, Field(min_length=8, max_length=128)]
Note = Annotated[str, StringConstraints(max_length=500)]


def shift_months(d: date, months: int) -> date:
    """Same day of the month, clamped to the month's end (31 Jan + 1 = 28/29 Feb).
    shortcut: a clamped day sticks (31 Jan -> 28 Feb -> 28 Mar); fix the date by hand."""
    total = d.year * 12 + d.month - 1 + months
    y, m = divmod(total, 12)
    return date(y, m + 1, min(d.day, calendar.monthrange(y, m + 1)[1]))


def sub_status(org: Organization, today: date) -> SubStatus:
    if org.status == OrgStatus.SUSPENDED:
        return "suspended"
    return "overdue" if today > org.next_due_on else "active"


# ---- schemas --------------------------------------------------------------------------------


class PlatformLoginIn(Schema):
    email: EmailStr
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class PlatformTokenOut(Schema):
    access_token: str
    token_type: str = "bearer"


class PlatformMeOut(Schema):
    id: uuid.UUID
    name: str
    email: str


class CenterIn(Schema):
    name: Name
    owner_name: Name
    owner_email: EmailStr
    owner_password: Password
    contact_phone: IndianMobile | None = None
    price_paise: Paise  # a month, all taxes included
    first_due_on: date

    @field_validator("owner_email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class CenterUpdate(Schema):
    name: Name | None = None
    contact_phone: IndianMobile | None = None
    price_paise: Paise | None = None
    next_due_on: date | None = None  # to correct a mistake by hand
    suspended: bool | None = None
    owner_password: Password | None = None  # the owner forgot theirs


class SubscriptionPaymentIn(Schema):
    amount_paise: PositivePaise
    paid_on: date | None = None  # defaults to today (IST)
    months: int = Field(default=1, ge=1, le=24)
    mode: OfflineMode
    reference: Annotated[str, StringConstraints(max_length=120)] | None = None
    notes: Note | None = None


class SubscriptionPaymentOut(Schema):
    id: uuid.UUID
    amount_paise: int
    paid_on: date
    months: int
    covers_from: date
    covers_to: date
    mode: PaymentMode
    reference: str | None
    notes: str | None


class CenterRow(Schema):
    id: uuid.UUID
    name: str
    created_at: datetime
    owner_name: str
    owner_email: str
    contact_phone: str | None
    status: SubStatus
    price_paise: int
    next_due_on: date
    last_paid_on: date | None
    # As of today
    students: int  # members not archived
    branches: int
    groups: int  # active groups
    teachers: int  # active teacher logins
    outstanding_paise: int  # unpaid on dues already past their due date
    # In the chosen range
    new_students: int  # members added
    collected_paise: int  # parents' payments recorded (online + offline)
    online_paise: int  # the part paid online
    messages: int  # WhatsApp messages sent
    classes_marked: int  # class days held with attendance
    received_paise: int  # what the center paid us
    expenses_paise: int  # what the center recorded spending (its expense list)
    expense_count: int
    last_active_at: datetime | None  # latest sign-in by anyone at the center
    gateway_connected: bool  # any branch can take online payments


class PlatformTotals(Schema):
    centers: int
    active: int
    overdue: int
    suspended: int
    monthly_revenue_paise: int  # sum of prices, suspended centers left out
    students: int
    # In the chosen range
    received_paise: int  # subscription payments received
    new_centers: int
    new_students: int
    collected_paise: int  # parents' payments through all centers
    messages: int
    expenses_paise: int  # what all centers recorded spending


class ExpenseSplit(Schema):
    name: str
    amount_paise: int
    count: int


class CentersOut(Schema):
    range_from: date
    range_to: date
    totals: PlatformTotals
    # Every center's spending by category, biggest first. Categories are each center's own,
    # so they're combined by name ("Rent" at two centers is one row).
    expense_categories: list[ExpenseSplit]
    centers: list[CenterRow]


class CenterUser(Schema):
    id: uuid.UUID
    name: str
    email: str
    role: Role
    active: bool
    last_login_at: datetime | None


class CenterBranch(Schema):
    id: uuid.UUID
    name: str
    gstin: str | None
    gateway_connected: bool
    students: int


class CenterMonth(Schema):
    month: date  # first of the month
    collected_paise: int
    online_paise: int
    new_students: int
    classes_marked: int
    messages: int
    received_paise: int  # what the center paid us
    spent_paise: int  # the center's own expenses


class CenterExpense(Schema):
    id: uuid.UUID
    title: str
    description: str | None
    category: str
    branch: str
    amount_paise: int
    spent_on: date


class CenterDetail(CenterRow):
    range_from: date
    range_to: date
    users: list[CenterUser]
    branch_list: list[CenterBranch]
    months: list[CenterMonth]  # each month of the range it existed in, newest first
    payments: list[SubscriptionPaymentOut]
    # Its expenses in the range: split by category and by branch (biggest first), and the
    # latest few, newest first.
    expense_categories: list[ExpenseSplit]
    expense_branches: list[ExpenseSplit]
    recent_expenses: list[CenterExpense]


class MySubscriptionOut(Schema):
    status: SubStatus
    price_paise: int
    next_due_on: date


# ---- sign in --------------------------------------------------------------------------------

_BAD_LOGIN = HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")


@router.post("/platform/auth/login", response_model=PlatformTokenOut)
async def platform_login(body: PlatformLoginIn, session: SessionDep) -> PlatformTokenOut:
    admin = await session.scalar(select(PlatformAdmin).where(PlatformAdmin.email == body.email))
    ok = await run_in_threadpool(
        verify_password, body.password, admin.password_hash if admin else DUMMY_PASSWORD_HASH
    )
    if admin is None or not ok:
        raise _BAD_LOGIN
    admin.last_login_at = utc_now()
    await session.commit()
    return PlatformTokenOut(access_token=create_platform_token(admin.id))


@router.get("/platform/me", response_model=PlatformMeOut)
async def platform_me(admin: CurrentPlatformAdmin) -> PlatformAdmin:
    return admin


# ---- figures --------------------------------------------------------------------------------


def _ist_start(d: date) -> datetime:
    """Midnight IST on `d`, as a UTC timestamp for comparing created_at columns."""
    return datetime.combine(d, time(), IST).astimezone(UTC)


def _range(range_from: date | None, range_to: date | None) -> tuple[date, date]:
    """Default: this month so far. The console sends 2000-01-01 for "all time"."""
    end = range_to or today_ist()
    start = range_from or end.replace(day=1)
    if start > end:
        raise unprocessable("range_from must be on or before range_to")
    return start, end


def _ist_date(ts: datetime) -> date:
    return ts.replace(tzinfo=ts.tzinfo or UTC).astimezone(IST).date()  # SQLite drops the zone


async def _counts(session: SessionDep, stmt) -> dict[uuid.UUID, int]:
    return {k: int(v or 0) for k, v in (await session.execute(stmt)).all()}


async def _rows(
    session: SessionDep, orgs: list[Organization], start: date, end: date
) -> list[CenterRow]:
    ids = [o.id for o in orgs]
    today = today_ist()
    start_ts, end_ts = _ist_start(start), _ist_start(end + timedelta(days=1))

    def per_org(col, model, *where):
        return select(model.org_id, col).where(model.org_id.in_(ids), *where).group_by(model.org_id)

    students = await _counts(session, per_org(func.count(), Member, Member.archived_at.is_(None)))
    new_students = await _counts(
        session,
        per_org(func.count(), Member, Member.created_at >= start_ts, Member.created_at < end_ts),
    )
    branches = await _counts(session, per_org(func.count(), Branch))
    gateways = await _counts(
        session, per_org(func.count(), Branch, Branch.cf_merchant_id.isnot(None))
    )
    groups = await _counts(session, per_org(func.count(), Group, Group.inactive_since.is_(None)))
    teachers = await _counts(
        session, per_org(func.count(), Admin, Admin.role == Role.TEACHER, Admin.is_active)
    )
    in_range = Payment.paid_on.between(start, end)
    collected = await _counts(session, per_org(func.sum(Payment.amount_paise), Payment, in_range))
    online = await _counts(
        session,
        per_org(
            func.sum(Payment.amount_paise), Payment, in_range, Payment.mode == PaymentMode.ONLINE
        ),
    )
    received = await _counts(
        session,
        per_org(
            func.sum(SubscriptionPayment.amount_paise),
            SubscriptionPayment,
            SubscriptionPayment.paid_on.between(start, end),
        ),
    )
    spent_where = (Expense, Expense.spent_on.between(start, end))
    spent = await _counts(session, per_org(func.sum(Expense.amount_paise), *spent_where))
    spent_count = await _counts(session, per_org(func.count(), *spent_where))
    classes = await _counts(
        session,
        per_org(
            func.count(),
            ClassSession,
            ClassSession.held_on.between(start, end),
            ClassSession.status == SessionStatus.HELD,
        ),
    )
    outstanding = await _counts(
        session,
        per_org(
            func.sum(Due.amount_paise - Due.paid_paise),
            Due,
            Due.status.in_((DueStatus.PENDING, DueStatus.PARTIAL)),
            Due.due_date < today,
        ),
    )
    messages = await _counts(
        session,
        per_org(
            func.count(),
            NotificationLog,
            NotificationLog.status == NotificationStatus.SENT,
            NotificationLog.created_at >= start_ts,
            NotificationLog.created_at < end_ts,
        ),
    )
    last_paid = dict(
        (
            await session.execute(
                per_org(func.max(SubscriptionPayment.paid_on), SubscriptionPayment)
            )
        ).all()
    )
    last_active = dict((await session.execute(per_org(func.max(Admin.last_login_at), Admin))).all())
    owners = {
        a.org_id: a
        for a in (
            await session.scalars(
                select(Admin)
                .where(Admin.org_id.in_(ids), Admin.role == Role.OWNER)
                .order_by(Admin.created_at.desc())  # the first owner wins below
            )
        ).all()
    }
    return [
        CenterRow(
            id=o.id,
            name=o.name,
            created_at=o.created_at,
            owner_name=owners[o.id].name if o.id in owners else "",
            owner_email=owners[o.id].email if o.id in owners else "",
            contact_phone=o.contact_phone,
            status=sub_status(o, today),
            price_paise=o.price_paise,
            next_due_on=o.next_due_on,
            last_paid_on=last_paid.get(o.id),
            students=students.get(o.id, 0),
            new_students=new_students.get(o.id, 0),
            branches=branches.get(o.id, 0),
            groups=groups.get(o.id, 0),
            teachers=teachers.get(o.id, 0),
            collected_paise=collected.get(o.id, 0),
            online_paise=online.get(o.id, 0),
            outstanding_paise=outstanding.get(o.id, 0),
            messages=messages.get(o.id, 0),
            classes_marked=classes.get(o.id, 0),
            received_paise=received.get(o.id, 0),
            expenses_paise=spent.get(o.id, 0),
            expense_count=spent_count.get(o.id, 0),
            last_active_at=last_active.get(o.id),
            gateway_connected=gateways.get(o.id, 0) > 0,
        )
        for o in orgs
    ]


@router.get("/platform/centers", response_model=CentersOut)
async def list_centers(
    _: CurrentPlatformAdmin,
    session: SessionDep,
    range_from: date | None = None,
    range_to: date | None = None,
) -> CentersOut:
    """Every center with platform totals. Status, students, groups and what parents owe are
    as of today; everything else covers the range (default: this month so far)."""
    start, end = _range(range_from, range_to)
    orgs = (await session.scalars(select(Organization).order_by(Organization.name))).all()
    rows = await _rows(session, list(orgs), start, end)
    return CentersOut(
        range_from=start,
        range_to=end,
        totals=PlatformTotals(
            centers=len(rows),
            active=sum(r.status == "active" for r in rows),
            overdue=sum(r.status == "overdue" for r in rows),
            suspended=sum(r.status == "suspended" for r in rows),
            monthly_revenue_paise=sum(r.price_paise for r in rows if r.status != "suspended"),
            students=sum(r.students for r in rows),
            received_paise=sum(r.received_paise for r in rows),
            new_centers=sum(start <= _ist_date(r.created_at) <= end for r in rows),
            new_students=sum(r.new_students for r in rows),
            collected_paise=sum(r.collected_paise for r in rows),
            messages=sum(r.messages for r in rows),
            expenses_paise=sum(r.expenses_paise for r in rows),
        ),
        expense_categories=await _expense_split(
            session, ExpenseCategory.name, Expense.spent_on.between(start, end)
        ),
        centers=rows,
    )


async def _expense_split(session: SessionDep, name_col, *where) -> list[ExpenseSplit]:
    """Expenses grouped by `name_col` (a category or branch name), biggest first. Names
    that differ only in case or spacing count as one."""
    rows = (
        await session.execute(
            select(name_col, Expense.amount_paise)
            .select_from(Expense)
            .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
            .join(Branch, Branch.id == Expense.branch_id)
            .where(*where)
        )
    ).all()
    split: dict[str, ExpenseSplit] = {}
    for name, amount in rows:
        row = split.setdefault(
            " ".join(name.lower().split()), ExpenseSplit(name=name, amount_paise=0, count=0)
        )
        row.amount_paise += amount
        row.count += 1
    return sorted(split.values(), key=lambda r: (-r.amount_paise, r.name.lower()))


async def _org(session: SessionDep, center_id: uuid.UUID) -> Organization:
    org = await session.get(Organization, center_id)
    if org is None:
        raise not_found("center")
    return org


async def _detail(
    session: SessionDep, org: Organization, start: date | None = None, end: date | None = None
) -> CenterDetail:
    start, end = _range(start, end)
    (row,) = await _rows(session, [org], start, end)
    # A wide range ("all time") starts at the center's first activity, not decades of empty
    # months. Payments can be back-dated to before the center was added.
    first_paid = await session.scalar(
        select(func.min(Payment.paid_on)).where(Payment.org_id == org.id)
    )
    first_spent = await session.scalar(
        select(func.min(Expense.spent_on)).where(Expense.org_id == org.id)
    )
    first = max(
        start, min(_ist_date(org.created_at), first_paid or end, first_spent or end)
    ).replace(day=1)
    first_ts, end_ts = _ist_start(first), _ist_start(end + timedelta(days=1))

    def bucket(d: date) -> date:
        return d.replace(day=1)

    collected: dict[date, int] = defaultdict(int)
    online: dict[date, int] = defaultdict(int)
    for paid_on, amount, mode in (
        await session.execute(
            select(Payment.paid_on, Payment.amount_paise, Payment.mode).where(
                Payment.org_id == org.id, Payment.paid_on.between(first, end)
            )
        )
    ).all():
        collected[bucket(paid_on)] += amount
        if mode == PaymentMode.ONLINE:
            online[bucket(paid_on)] += amount
    received: dict[date, int] = defaultdict(int)
    for paid_on, amount in (
        await session.execute(
            select(SubscriptionPayment.paid_on, SubscriptionPayment.amount_paise).where(
                SubscriptionPayment.org_id == org.id,
                SubscriptionPayment.paid_on.between(first, end),
            )
        )
    ).all():
        received[bucket(paid_on)] += amount
    new: dict[date, int] = defaultdict(int)
    for (created,) in (
        await session.execute(
            select(Member.created_at).where(
                Member.org_id == org.id, Member.created_at >= first_ts, Member.created_at < end_ts
            )
        )
    ).all():
        new[bucket(_ist_date(created))] += 1
    classes: dict[date, int] = defaultdict(int)
    for (held_on,) in (
        await session.execute(
            select(ClassSession.held_on).where(
                ClassSession.org_id == org.id,
                ClassSession.held_on.between(first, end),
                ClassSession.status == SessionStatus.HELD,
            )
        )
    ).all():
        classes[bucket(held_on)] += 1
    spent: dict[date, int] = defaultdict(int)
    for spent_on, amount in (
        await session.execute(
            select(Expense.spent_on, Expense.amount_paise).where(
                Expense.org_id == org.id, Expense.spent_on.between(first, end)
            )
        )
    ).all():
        spent[bucket(spent_on)] += amount
    in_range = (Expense.org_id == org.id, Expense.spent_on.between(start, end))
    recent = (
        await session.execute(
            select(Expense, ExpenseCategory.name, Branch.name)
            .join(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
            .join(Branch, Branch.id == Expense.branch_id)
            .where(*in_range)
            .order_by(Expense.spent_on.desc(), Expense.created_at.desc())
            .limit(10)
        )
    ).all()
    sent: dict[date, int] = defaultdict(int)
    for (created,) in (
        await session.execute(
            select(NotificationLog.created_at).where(
                NotificationLog.org_id == org.id,
                NotificationLog.status == NotificationStatus.SENT,
                NotificationLog.created_at >= first_ts,
                NotificationLog.created_at < end_ts,
            )
        )
    ).all():
        sent[bucket(_ist_date(created))] += 1

    months = []
    m = bucket(end)
    while m >= first:
        months.append(m)
        m = add_months(m, -1)
    users = (
        await session.scalars(
            select(Admin).where(Admin.org_id == org.id).order_by(Admin.role, Admin.name)
        )
    ).all()
    branch_rows = (
        await session.scalars(
            select(Branch).where(Branch.org_id == org.id).order_by(Branch.created_at)
        )
    ).all()
    branch_students = dict(
        (
            await session.execute(
                select(Member.branch_id, func.count())
                .where(Member.org_id == org.id, Member.archived_at.is_(None))
                .group_by(Member.branch_id)
            )
        ).all()
    )
    payments = (
        await session.scalars(
            select(SubscriptionPayment)
            .where(SubscriptionPayment.org_id == org.id)
            .order_by(SubscriptionPayment.covers_from.desc(), SubscriptionPayment.created_at.desc())
        )
    ).all()
    return CenterDetail(
        **row.model_dump(),
        range_from=start,
        range_to=end,
        users=[
            CenterUser(
                id=u.id,
                name=u.name,
                email=u.email,
                role=u.role,
                active=u.is_active,
                last_login_at=u.last_login_at,
            )
            for u in users
        ],
        branch_list=[
            CenterBranch(
                id=b.id,
                name=b.name,
                gstin=b.gstin,
                gateway_connected=b.has_payment_account,
                students=branch_students.get(b.id, 0),
            )
            for b in branch_rows
        ],
        months=[
            CenterMonth(
                month=m,
                collected_paise=collected[m],
                online_paise=online[m],
                new_students=new[m],
                classes_marked=classes[m],
                messages=sent[m],
                received_paise=received[m],
                spent_paise=spent[m],
            )
            for m in months
        ],
        payments=[SubscriptionPaymentOut.model_validate(p) for p in payments],
        expense_categories=await _expense_split(session, ExpenseCategory.name, *in_range),
        expense_branches=await _expense_split(session, Branch.name, *in_range),
        recent_expenses=[
            CenterExpense(
                id=e.id,
                title=e.title,
                description=e.description,
                category=category,
                branch=branch,
                amount_paise=e.amount_paise,
                spent_on=e.spent_on,
            )
            for e, category, branch in recent
        ],
    )


@router.get("/platform/centers/{center_id}", response_model=CenterDetail)
async def get_center(
    center_id: uuid.UUID,
    _: CurrentPlatformAdmin,
    session: SessionDep,
    range_from: date | None = None,
    range_to: date | None = None,
) -> CenterDetail:
    """One center. Usage figures and the month-by-month table cover the range (default:
    this month so far); the subscription, people and branches are as of today."""
    return await _detail(session, await _org(session, center_id), range_from, range_to)


# ---- manage centers -------------------------------------------------------------------------


async def _unique_slug(session: SessionDep, name: str) -> str:
    base = slugify(name)
    slug = base
    while await session.scalar(select(Organization.id).where(Organization.slug == slug)):
        slug = f"{base}-{random_suffix()}"
    return slug


_EMAIL_TAKEN = "an account with this email already exists"


@router.post("/platform/centers", response_model=CenterDetail, status_code=201)
async def create_center(
    body: CenterIn, _: CurrentPlatformAdmin, session: SessionDep
) -> CenterDetail:
    """A center, its owner's login (you share the email and password) and a first branch."""
    if await session.scalar(select(Admin.id).where(Admin.email == body.owner_email)):
        raise conflict(_EMAIL_TAKEN)
    org = Organization(
        name=body.name,
        slug=await _unique_slug(session, body.name),
        contact_phone=body.contact_phone,
        price_paise=body.price_paise,
        next_due_on=body.first_due_on,
    )
    session.add(org)
    await session.flush()
    session.add_all(
        [
            Admin(
                org_id=org.id,
                email=body.owner_email,
                name=body.owner_name,
                role=Role.OWNER,
                password_hash=await run_in_threadpool(hash_password, body.owner_password),
            ),
            Branch(org_id=org.id, name="Main branch", invoice_prefix="MAIN"),
            *(ExpenseCategory(org_id=org.id, name=n) for n in DEFAULT_EXPENSE_CATEGORIES),
        ]
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict(_EMAIL_TAKEN) from None
    return await _detail(session, org)


@router.patch("/platform/centers/{center_id}", response_model=CenterDetail)
async def update_center(
    center_id: uuid.UUID, body: CenterUpdate, _: CurrentPlatformAdmin, session: SessionDep
) -> CenterDetail:
    org = await _org(session, center_id)
    data = body.model_dump(exclude_unset=True)
    for key in ("name", "price_paise", "next_due_on"):
        if data.get(key) is not None:
            setattr(org, key, data[key])
    if "contact_phone" in data:  # null clears it
        org.contact_phone = data["contact_phone"]
    if body.suspended is not None:
        org.status = OrgStatus.SUSPENDED if body.suspended else OrgStatus.ACTIVE
    if body.owner_password is not None:
        owner = await session.scalar(
            select(Admin)
            .where(Admin.org_id == org.id, Admin.role == Role.OWNER)
            .order_by(Admin.created_at)
        )
        if owner is None:
            raise unprocessable("this center has no owner login")
        owner.password_hash = await run_in_threadpool(hash_password, body.owner_password)
    await session.commit()
    return await _detail(session, org)


@router.post("/platform/centers/{center_id}/payments", response_model=CenterDetail, status_code=201)
async def record_subscription_payment(
    center_id: uuid.UUID, body: SubscriptionPaymentIn, _: CurrentPlatformAdmin, session: SessionDep
) -> CenterDetail:
    """The center paid us: it now covers `months` more from its due date."""
    org = await _org(session, center_id)
    covers_from = org.next_due_on
    org.next_due_on = shift_months(covers_from, body.months)
    session.add(
        SubscriptionPayment(
            org_id=org.id,
            amount_paise=body.amount_paise,
            paid_on=body.paid_on or today_ist(),
            months=body.months,
            covers_from=covers_from,
            covers_to=org.next_due_on - timedelta(days=1),
            mode=body.mode,
            reference=body.reference,
            notes=body.notes,
        )
    )
    await session.commit()
    return await _detail(session, org)


@router.delete("/platform/centers/{center_id}/payments/{payment_id}", response_model=CenterDetail)
async def delete_subscription_payment(
    center_id: uuid.UUID, payment_id: uuid.UUID, _: CurrentPlatformAdmin, session: SessionDep
) -> CenterDetail:
    """Undo a payment recorded by mistake. Only the latest one, so the due date steps back
    exactly to where it was."""
    org = await _org(session, center_id)
    latest = await session.scalar(
        select(SubscriptionPayment)
        .where(SubscriptionPayment.org_id == org.id)
        .order_by(SubscriptionPayment.covers_from.desc(), SubscriptionPayment.created_at.desc())
    )
    if latest is None or latest.id != payment_id:
        raise unprocessable("only the latest payment can be removed")
    org.next_due_on = latest.covers_from
    await session.delete(latest)
    await session.commit()
    return await _detail(session, org)


# ---- the center's own view -----------------------------------------------------------------


@router.get("/subscription", response_model=MySubscriptionOut)
async def my_subscription(admin: CurrentAdmin, session: SessionDep) -> MySubscriptionOut:
    """What the center pays for FeeLink and when the next payment is due. Owners only."""
    org = await _org(session, admin.org_id)
    return MySubscriptionOut(
        status=sub_status(org, today_ist()),
        price_paise=org.price_paise,
        next_due_on=org.next_due_on,
    )
