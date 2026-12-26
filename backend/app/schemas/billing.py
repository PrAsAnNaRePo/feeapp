import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import DueSource, DueStatus, PaymentMode
from app.schemas.common import IndianMobile, Name, PositivePaise, Schema

Note = Annotated[str, StringConstraints(max_length=500)]
Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]

DueFilter = Literal["pending", "partial", "paid", "cancelled", "overdue", "unpaid"]
DueSort = Literal["due", "-due", "paid", "-paid", "amount", "-amount", "balance", "-balance"]
OfflineMode = Literal[
    PaymentMode.CASH, PaymentMode.UPI_DIRECT, PaymentMode.BANK_TRANSFER, PaymentMode.CHEQUE
]


class Ref(Schema):
    id: uuid.UUID
    name: str


class PayerRef(Ref):
    phone: str


class InvoiceRef(Schema):
    id: uuid.UUID
    number: str


class PaymentOut(Schema):
    id: uuid.UUID
    amount_paise: int
    mode: PaymentMode
    paid_on: date
    reference: str | None
    gateway_payment_id: str | None
    notes: str | None
    invoice: InvoiceRef | None
    created_at: datetime


class DueOut(Schema):
    id: uuid.UUID
    branch_id: uuid.UUID
    payer: PayerRef  # the member, or the ad-hoc payer for instant collect
    member_id: uuid.UUID | None
    group: Ref | None
    source: DueSource
    title: str
    period_start: date | None
    period_end: date | None
    installment_seq: int | None
    notes: str | None
    amount_paise: int
    paid_paise: int
    outstanding_paise: int
    due_date: date
    status: DueStatus
    is_overdue: bool
    event_id: uuid.UUID | None
    link_sent_at: datetime | None
    last_reminded_at: datetime | None
    created_at: datetime
    last_paid_on: date | None = None  # most recent payment; None until something is paid


class NotificationOut(Schema):
    id: uuid.UUID
    kind: str
    template: str
    to_phone: str | None
    status: str
    error: str | None
    created_at: datetime


class DueDetail(DueOut):
    payments: list[PaymentOut]
    pay_url: str | None  # the parent's payment link, once created
    notifications: list[NotificationOut]


class OfflinePaymentIn(Schema):
    amount_paise: PositivePaise
    mode: OfflineMode
    paid_on: date | None = None  # defaults to today (IST)
    reference: Annotated[str, StringConstraints(max_length=120)] | None = None
    notes: Note | None = None
    send_receipt: bool = True  # WhatsApp the receipt PDF to the payer


class BulkSendIn(Schema):
    due_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]


class BulkSendOut(Schema):
    sent: int
    skipped: int  # no WhatsApp consent/phone, or not unpaid
    failed: int


class BulkRemindIn(Schema):
    due_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=2000)]


class InstantCollectIn(Schema):
    """Either pick a registered member, or type a name + phone for someone new."""

    branch_id: uuid.UUID
    group_id: uuid.UUID | None = None  # collected from a group's page: counts under that group
    member_id: uuid.UUID | None = None
    payer_name: Name | None = None
    payer_phone: IndianMobile | None = None
    amount_paise: PositivePaise
    title: Title = "Fee payment"
    notes: Note | None = None
    due_date: date | None = None  # defaults to today (IST)
    send_link: bool = True  # WhatsApp the payment link right away

    @model_validator(mode="after")
    def _payer(self) -> "InstantCollectIn":
        if self.member_id:
            if self.payer_name or self.payer_phone:
                raise ValueError("give member_id or payer_name + payer_phone, not both")
        elif not (self.payer_name and self.payer_phone):
            raise ValueError("payer_name and payer_phone are required without member_id")
        return self


class BillingRunOut(Schema):
    created: int


# ---- dashboard ----------------------------------------------------------------


class DashboardTotals(Schema):
    collected_paise: int  # payments received in the range
    billed_paise: int  # dues falling due in the range
    outstanding_paise: int  # still unpaid on dues falling due in the range
    overdue_paise: int  # unpaid and past due date (as of today)


Granularity = Literal["day", "week", "month"]


class TrendPoint(Schema):
    start: date  # the day, the Monday of the week, or the 1st of the month
    billed_paise: int
    collected_paise: int
    payers: int  # different students (or one-off payers) who paid in this bucket


class GroupPerformance(Schema):
    group: Ref
    members: int
    billed_paise: int
    collected_paise: int
    outstanding_paise: int


class DashboardOut(Schema):
    range_from: date
    range_to: date
    totals: DashboardTotals
    by: Granularity
    trend: list[TrendPoint]
    groups: list[GroupPerformance]
