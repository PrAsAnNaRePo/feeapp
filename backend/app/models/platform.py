"""The platform owner's side: their login, and what each center has paid them."""

import uuid
from datetime import date, datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import PaymentMode


class PlatformAdmin(IdMixin, TimestampMixin, Base):
    """Signs in to the console at /platform. Created from the command line only."""

    __tablename__ = "platform_admins"

    email: Mapped[str] = mapped_column(String(254), unique=True)  # stored lowercase
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    last_login_at: Mapped[datetime | None]


class SubscriptionPayment(IdMixin, TimestampMixin, Base):
    """A center paying us by hand for some months of FeeLink."""

    __tablename__ = "subscription_payments"

    org_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    amount_paise: Mapped[int]
    paid_on: Mapped[date]
    months: Mapped[int]
    covers_from: Mapped[date]  # the due date this payment settled
    covers_to: Mapped[date]  # last day covered; the next due date is the day after
    mode: Mapped[PaymentMode] = mapped_column(str_enum(PaymentMode))
    reference: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(String(500))
