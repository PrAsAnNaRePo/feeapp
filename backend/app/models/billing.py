import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import DueSource, DueStatus, InvoiceKind, OrderStatus, PaymentMode
from app.models.group import Enrollment, Group
from app.models.member import Member


class Event(IdMixin, TimestampMixin, Base):
    """A one-off paid thing: workshop, trip, exam fee."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_org_branch", "org_id", "branch_id"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(1000))
    event_date: Mapped[date]
    amount_paise: Mapped[int]
    archived_at: Mapped[datetime | None]


class Due(IdMixin, TimestampMixin, Base):
    """Something a payer owes: one month's fee, one installment, an instant request...

    What's owed (Due) is kept apart from what was paid (Payment).
    paid_paise is a running total kept in sync with payments in the same transaction,
    so lists and dashboards don't have to sum payments every time.
    """

    __tablename__ = "dues"
    __table_args__ = (
        # Makes due generation idempotent: one due per enrollment per billing slot.
        UniqueConstraint("enrollment_id", "billing_key"),
        # One due per member per event.
        UniqueConstraint("event_id", "member_id"),
        Index("ix_dues_org_branch_due_date", "org_id", "branch_id", "due_date"),
        Index("ix_dues_member", "member_id"),
        Index("ix_dues_group", "group_id"),
        CheckConstraint(
            "paid_paise >= 0 AND paid_paise <= amount_paise", name="paid_within_amount"
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("member_id IS NOT NULL OR payer_phone IS NOT NULL", name="has_payer"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    # A registered member, or (instant collect) just a name + phone.
    member_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("members.id"))
    payer_name: Mapped[str | None] = mapped_column(String(120))
    payer_phone: Mapped[str | None] = mapped_column(String(16))

    enrollment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("enrollments.id"))
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("groups.id"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id"))
    # "p:2026-06-01" (period), "i:2" (installment), "once", "a:2026-08" (attendance month).
    # Null for ad-hoc dues.
    billing_key: Mapped[str | None] = mapped_column(String(40))

    source: Mapped[DueSource] = mapped_column(str_enum(DueSource))
    title: Mapped[str] = mapped_column(String(200))
    period_start: Mapped[date | None]
    period_end: Mapped[date | None]
    installment_seq: Mapped[int | None]
    notes: Mapped[str | None] = mapped_column(String(500))

    amount_paise: Mapped[int]
    paid_paise: Mapped[int] = mapped_column(default=0)
    due_date: Mapped[date]
    status: Mapped[DueStatus] = mapped_column(str_enum(DueStatus), default=DueStatus.PENDING)
    cancelled_at: Mapped[datetime | None]

    link_sent_at: Mapped[datetime | None]
    last_reminded_at: Mapped[datetime | None]

    member: Mapped[Member | None] = relationship(lazy="raise")
    group: Mapped[Group | None] = relationship(lazy="raise")
    event: Mapped[Event | None] = relationship(lazy="raise")
    enrollment: Mapped[Enrollment | None] = relationship(lazy="raise")
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="due", lazy="raise", order_by="Payment.created_at"
    )

    @property
    def outstanding_paise(self) -> int:
        return 0 if self.status == DueStatus.CANCELLED else self.amount_paise - self.paid_paise


class Payment(IdMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        Index("ix_payments_org_paid_on", "org_id", "paid_on"),
        Index("ix_payments_due", "due_id"),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    due_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dues.id"))
    amount_paise: Mapped[int]
    mode: Mapped[PaymentMode] = mapped_column(str_enum(PaymentMode))
    paid_on: Mapped[date]  # IST calendar date; reports group by this
    reference: Mapped[str | None] = mapped_column(String(120))  # UTR, cheque no
    # Cashfree's cf_payment_id; unique so a webhook + reconciliation can't double-record.
    gateway_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    notes: Mapped[str | None] = mapped_column(String(500))
    recorded_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"))

    due: Mapped[Due] = relationship(back_populates="payments", lazy="raise")
    invoice: Mapped["Invoice | None"] = relationship(back_populates="payment", lazy="raise")


class InvoiceCounter(Base):
    """Next invoice number per branch per Indian financial year (Apr-Mar).

    Row-locked while issuing, so numbers are sequential with no gaps or duplicates.
    """

    __tablename__ = "invoice_counters"

    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"), primary_key=True)
    fy: Mapped[str] = mapped_column(String(5), primary_key=True)  # "26-27"
    next_no: Mapped[int] = mapped_column(default=1)


class Invoice(IdMixin, TimestampMixin, Base):
    """Tax invoice (GST-registered branch) or payment receipt. One per payment.

    Immutable once issued: `snapshot` holds every printed field, so the PDF can be
    re-rendered identically forever even if the branch or member changes later.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("org_id", "number"),
        Index("ix_invoices_org_branch_issued", "org_id", "branch_id", "issued_on"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), unique=True)
    number: Mapped[str] = mapped_column(String(16))
    kind: Mapped[InvoiceKind] = mapped_column(str_enum(InvoiceKind))
    issued_on: Mapped[date]
    taxable_paise: Mapped[int]
    cgst_paise: Mapped[int] = mapped_column(default=0)
    sgst_paise: Mapped[int] = mapped_column(default=0)
    igst_paise: Mapped[int] = mapped_column(default=0)
    total_paise: Mapped[int]
    snapshot: Mapped[dict[str, Any]]
    # Unguessable id for the public download link sent to parents.
    public_token: Mapped[str] = mapped_column(String(32), unique=True)

    payment: Mapped[Payment] = relationship(back_populates="invoice", lazy="raise")


class PayToken(IdMixin, TimestampMixin, Base):
    """The /pay/{token} link sent to parents. One stable link per due."""

    __tablename__ = "pay_tokens"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    due_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dues.id"), unique=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)

    due: Mapped[Due] = relationship(lazy="raise")


class GatewayOrder(IdMixin, TimestampMixin, Base):
    """A Cashfree order created when a parent clicks Pay."""

    __tablename__ = "gateway_orders"
    __table_args__ = (Index("ix_gateway_orders_status_created", "status", "created_at"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    due_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dues.id"), index=True)
    order_id: Mapped[str] = mapped_column(String(50), unique=True)  # ours, sent to Cashfree
    merchant_id: Mapped[str | None] = mapped_column(String(40))
    payment_session_id: Mapped[str] = mapped_column(String(255))
    amount_paise: Mapped[int]
    status: Mapped[OrderStatus] = mapped_column(str_enum(OrderStatus), default=OrderStatus.ACTIVE)
    error: Mapped[str | None] = mapped_column(String(500))

    due: Mapped[Due] = relationship(lazy="raise")


class WebhookEvent(IdMixin, TimestampMixin, Base):
    """Every webhook received, deduplicated; kept for audit and debugging."""

    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_key"),)

    provider: Mapped[str] = mapped_column(String(20))
    event_key: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]]
    processed_at: Mapped[datetime | None]
    error: Mapped[str | None] = mapped_column(String(500))
