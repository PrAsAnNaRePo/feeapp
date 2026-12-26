import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import NotificationKind, NotificationStatus


class ReminderRule(IdMixin, TimestampMixin, Base):
    """A day of the month (1-28) on which a group's unpaid fees due that month get a
    reminder with the payment link. A group has at most two."""

    __tablename__ = "reminder_rules"
    __table_args__ = (
        UniqueConstraint("group_id", "day"),
        CheckConstraint("day BETWEEN 1 AND 28", name="day_range"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"))
    day: Mapped[int]


class NotificationLog(IdMixin, TimestampMixin, Base):
    """Every WhatsApp message we tried to send."""

    __tablename__ = "notification_logs"
    __table_args__ = (
        # A rule fires at most once per due (null rule_id = manual/link/receipt: no limit).
        UniqueConstraint("due_id", "rule_id"),
        Index("ix_notification_logs_org_created", "org_id", "created_at"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    due_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dues.id"), index=True)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reminder_rules.id", ondelete="SET NULL")
    )
    kind: Mapped[NotificationKind] = mapped_column(str_enum(NotificationKind))
    to_phone: Mapped[str | None] = mapped_column(String(16))
    template: Mapped[str] = mapped_column(String(60))
    status: Mapped[NotificationStatus] = mapped_column(str_enum(NotificationStatus))
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    error: Mapped[str | None] = mapped_column(String(500))
