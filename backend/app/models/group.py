import uuid
from datetime import date, datetime

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import (
    BillingCycle,
    BillingType,
    InstallmentDueRule,
    JoinPolicy,
    Recurrence,
)
from app.models.member import Member


class Group(IdMixin, TimestampMixin, Base):
    """A batch, e.g. "Class 11" or "Class 12 - Evening"."""

    __tablename__ = "groups"
    __table_args__ = (
        UniqueConstraint("branch_id", "name"),
        Index("ix_groups_org_branch", "org_id", "branch_id"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    name: Mapped[str] = mapped_column(String(120))
    billing_type: Mapped[BillingType] = mapped_column(str_enum(BillingType))

    # Set to the creation day and never shown; only anchors where quarterly/yearly cycles begin.
    start_date: Mapped[date]
    # ISO weekdays, Monday=1 ... Sunday=7
    working_days: Mapped[list[int]] = mapped_column(JSON, default=list)
    attendance_enabled: Mapped[bool] = mapped_column(default=False)
    join_policy: Mapped[JoinPolicy] = mapped_column(str_enum(JoinPolicy), default=JoinPolicy.FULL)
    # Set while the group is switched off (paused): nothing is billed or reminded.
    inactive_since: Mapped[datetime | None]
    # Finished pauses as [from, to] ISO dates; billing skips periods starting inside one.
    pauses: Mapped[list[list[str]]] = mapped_column(JSON, default=list, server_default="[]")

    fee_plan: Mapped["FeePlan"] = relationship(
        back_populates="group", lazy="raise", cascade="all, delete-orphan", uselist=False
    )
    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="group", lazy="raise")
    # The group's own reminders; when it has none, the branch's reminders apply.
    reminder_rules: Mapped[list["ReminderRule"]] = relationship(  # noqa: F821
        lazy="raise", cascade="all, delete-orphan"
    )


class FeePlan(IdMixin, TimestampMixin, Base):
    """How a group is billed. Exactly one per group.

    fixed:      amount_paise + recurrence (+ due_day when recurring),
                optionally split into installments when recurrence is one_time.
    attendance: rate_per_class_paise + cycle.
    """

    __tablename__ = "fee_plans"

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), unique=True
    )
    amount_paise: Mapped[int | None]
    recurrence: Mapped[Recurrence | None] = mapped_column(str_enum(Recurrence))
    due_day: Mapped[int | None]  # 1-28, day of the period the fee is due
    rate_per_class_paise: Mapped[int | None]
    cycle: Mapped[BillingCycle | None] = mapped_column(str_enum(BillingCycle))
    installments_enabled: Mapped[bool] = mapped_column(default=False)

    group: Mapped[Group] = relationship(back_populates="fee_plan", lazy="raise")
    installments: Mapped[list["InstallmentTemplate"]] = relationship(
        back_populates="fee_plan",
        lazy="raise",
        cascade="all, delete-orphan",
        order_by="InstallmentTemplate.seq",
    )


class InstallmentTemplate(IdMixin, Base):
    """One slice of a fixed course fee, e.g. "2nd installment, 30%, due 1 Aug"."""

    __tablename__ = "installment_templates"
    __table_args__ = (UniqueConstraint("fee_plan_id", "seq"),)

    fee_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_plans.id", ondelete="CASCADE"))
    seq: Mapped[int]
    label: Mapped[str] = mapped_column(String(80))
    amount_paise: Mapped[int]  # always resolved to paise; percent input is converted
    due_rule: Mapped[InstallmentDueRule] = mapped_column(str_enum(InstallmentDueRule))
    due_date: Mapped[date | None]  # for fixed_date
    offset_days: Mapped[int | None]  # for offset_days (days after joining)

    fee_plan: Mapped[FeePlan] = relationship(back_populates="installments", lazy="raise")


class Enrollment(IdMixin, TimestampMixin, Base):
    """A member's membership in a group. Dues hang off this, not the member."""

    __tablename__ = "enrollments"
    __table_args__ = (
        # A member can only be actively enrolled once per group.
        Index(
            "uq_enrollments_active_member_group",
            "member_id",
            "group_id",
            unique=True,
            postgresql_where=text("active"),
            sqlite_where=text("active"),
        ),
        Index("ix_enrollments_group", "group_id"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id"))
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"))
    joined_on: Mapped[date]
    left_on: Mapped[date | None]
    fee_override_paise: Mapped[int | None]
    # False = frozen (or the member was archived): left_on is the day it was switched off.
    active: Mapped[bool] = mapped_column(default=True)
    # Finished freezes as [from, to] ISO dates; billing and attendance skip the days between.
    pauses: Mapped[list[list[str]]] = mapped_column(JSON, default=list, server_default="[]")

    member: Mapped[Member] = relationship(back_populates="enrollments", lazy="raise")
    group: Mapped[Group] = relationship(back_populates="enrollments", lazy="raise")
