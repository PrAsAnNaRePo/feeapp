import uuid
from datetime import date, datetime

from sqlalchemy import Column, ForeignKey, String, Table, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import GstPricing, OrgStatus, Role


class Organization(IdMixin, TimestampMixin, Base):
    """A tuition center: the tenant. Everything else hangs off org_id."""

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    status: Mapped[OrgStatus] = mapped_column(str_enum(OrgStatus), default=OrgStatus.ACTIVE)
    contact_phone: Mapped[str | None] = mapped_column(String(16))
    # The subscription, paid to us by hand: a monthly price (all taxes included) and the
    # date the next payment is due. Overdue once that date has passed.
    price_paise: Mapped[int] = mapped_column(default=0, server_default="0")
    next_due_on: Mapped[date]

    branches: Mapped[list["Branch"]] = relationship(
        back_populates="org", lazy="raise", order_by="Branch.created_at"
    )


class Admin(IdMixin, TimestampMixin, Base):
    __tablename__ = "admins"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored lowercase
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    last_login_at: Mapped[datetime | None]
    role: Mapped[Role] = mapped_column(str_enum(Role), default=Role.OWNER, server_default="owner")

    org: Mapped[Organization] = relationship(lazy="raise")


# Which groups a teacher marks attendance for (any branch of their center).
teacher_groups = Table(
    "teacher_groups",
    Base.metadata,
    Column("admin_id", ForeignKey("admins.id", ondelete="CASCADE"), primary_key=True),
    Column("group_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Branch(IdMixin, TimestampMixin, Base):
    __tablename__ = "branches"
    __table_args__ = (
        UniqueConstraint("org_id", "name"),
        # One invoice series per prefix within an org (GST: series must be unique).
        UniqueConstraint("org_id", "invoice_prefix"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))

    # Printed on invoices / receipts.
    legal_name: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(500))
    state_code: Mapped[str | None] = mapped_column(String(2))  # GST state code, e.g. "33"
    gstin: Mapped[str | None] = mapped_column(String(15))
    gst_pricing: Mapped[GstPricing] = mapped_column(
        str_enum(GstPricing), default=GstPricing.INCLUSIVE
    )
    invoice_prefix: Mapped[str] = mapped_column(String(4))
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Kolkata")
    # Cashfree merchant this branch collects into (set by partner onboarding).
    cf_merchant_id: Mapped[str | None] = mapped_column(String(40))
    # Send payment links on WhatsApp automatically shortly before dues fall due.
    auto_send_links: Mapped[bool] = mapped_column(default=True)

    org: Mapped[Organization] = relationship(back_populates="branches", lazy="raise")

    @property
    def has_payment_account(self) -> bool:
        return bool(self.cf_merchant_id)
