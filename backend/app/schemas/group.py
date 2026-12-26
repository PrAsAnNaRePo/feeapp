import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.models.enums import (
    BillingCycle,
    BillingType,
    InstallmentDueRule,
    JoinPolicy,
    Recurrence,
)
from app.schemas.common import Name, PositivePaise, Schema

Label = Annotated[str, StringConstraints(min_length=1, max_length=80)]
Weekday = Annotated[int, Field(ge=1, le=7)]  # ISO: Monday=1 ... Sunday=7


# ---- fee plan input -------------------------------------------------------


class InstallmentIn(Schema):
    label: Label
    # Give either an exact amount or a percentage of the total (same mode for all rows).
    amount_paise: PositivePaise | None = None
    percent: Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)] | None = None
    due_rule: InstallmentDueRule
    due_date: date | None = None
    offset_days: Annotated[int, Field(ge=0, le=3650)] | None = None

    @model_validator(mode="after")
    def _check(self) -> "InstallmentIn":
        if (self.amount_paise is None) == (self.percent is None):
            raise ValueError("give exactly one of amount_paise or percent")
        if self.due_rule == InstallmentDueRule.FIXED_DATE:
            if self.due_date is None or self.offset_days is not None:
                raise ValueError("fixed_date installments need due_date only")
        elif self.due_rule == InstallmentDueRule.OFFSET_DAYS:
            if self.offset_days is None or self.due_date is not None:
                raise ValueError("offset_days installments need offset_days only")
        elif self.due_date is not None or self.offset_days is not None:
            raise ValueError("on_join installments take no due_date or offset_days")
        return self


class FixedFeeIn(Schema):
    type: Literal["fixed"] = "fixed"
    amount_paise: PositivePaise
    recurrence: Recurrence
    due_day: Annotated[int, Field(ge=1, le=28)] | None = None
    installments: Annotated[list[InstallmentIn], Field(min_length=2, max_length=24)] | None = None

    @model_validator(mode="after")
    def _check(self) -> "FixedFeeIn":
        recurring = self.recurrence != Recurrence.ONE_TIME
        if recurring and self.due_day is None:
            raise ValueError("due_day is required for recurring fees")
        if not recurring and self.due_day is not None:
            raise ValueError("due_day only applies to recurring fees")
        if self.installments is None:
            return self
        if recurring:
            raise ValueError("installments are only allowed for one-time fees")
        by_amount = [i.amount_paise is not None for i in self.installments]
        if any(by_amount) and not all(by_amount):
            raise ValueError("use amounts for all installments or percentages for all")
        if all(by_amount):
            if sum(i.amount_paise for i in self.installments) != self.amount_paise:  # type: ignore[misc]
                raise ValueError("installment amounts must add up to amount_paise")
        elif sum(i.percent for i in self.installments) != 100:  # type: ignore[misc]
            raise ValueError("installment percentages must add up to 100")
        return self


class AttendanceFeeIn(Schema):
    type: Literal["attendance"] = "attendance"
    rate_per_class_paise: PositivePaise
    cycle: BillingCycle = BillingCycle.MONTHLY


FeeIn = Annotated[FixedFeeIn | AttendanceFeeIn, Field(discriminator="type")]


# ---- group input ------------------------------------------------------------


def _clean_weekdays(days: list[int]) -> list[int]:
    if len(set(days)) != len(days):
        raise ValueError("working_days must not repeat")
    return sorted(days)


# Days of the month (1-28) to send payment-link reminders on; at most two.
ReminderDays = Annotated[list[Annotated[int, Field(ge=1, le=28)]], Field(max_length=2)]


def _clean_reminders(v: list[int] | None) -> list[int] | None:
    return None if v is None else sorted(set(v))


class GroupCreate(Schema):
    branch_id: uuid.UUID
    name: Name
    fee: FeeIn
    working_days: list[Weekday] = []
    attendance_enabled: bool = False
    join_policy: JoinPolicy = JoinPolicy.FULL
    reminders: ReminderDays = []

    @field_validator("working_days")
    @classmethod
    def _weekdays(cls, v: list[int]) -> list[int]:
        return _clean_weekdays(v)

    _reminders = field_validator("reminders")(_clean_reminders)

    @model_validator(mode="after")
    def _check(self) -> "GroupCreate":
        if isinstance(self.fee, AttendanceFeeIn):
            # Attendance-billed groups can't work without attendance.
            self.attendance_enabled = True
        if self.attendance_enabled and not self.working_days:
            raise ValueError("pick at least one working day when attendance is enabled")
        return self

    @property
    def billing_type(self) -> BillingType:
        return BillingType(self.fee.type)


class GroupUpdate(Schema):
    """Billing type can't change; fee details change via PUT /groups/{id}/fee."""

    name: Name | None = None
    working_days: list[Weekday] | None = None
    attendance_enabled: bool | None = None
    join_policy: JoinPolicy | None = None
    active: bool | None = None
    reminders: ReminderDays | None = None

    _reminders = field_validator("reminders")(_clean_reminders)

    @field_validator("working_days")
    @classmethod
    def _weekdays(cls, v: list[int] | None) -> list[int] | None:
        return None if v is None else _clean_weekdays(v)


# ---- output -----------------------------------------------------------------


class InstallmentOut(Schema):
    seq: int
    label: str
    amount_paise: int
    due_rule: InstallmentDueRule
    due_date: date | None
    offset_days: int | None


class FeePlanOut(Schema):
    amount_paise: int | None
    recurrence: Recurrence | None
    due_day: int | None
    rate_per_class_paise: int | None
    cycle: BillingCycle | None
    installments_enabled: bool
    installments: list[InstallmentOut]


class GroupOut(Schema):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    billing_type: BillingType
    working_days: list[int]
    attendance_enabled: bool
    join_policy: JoinPolicy
    reminders: list[int]  # days of the month; [] = no reminders
    fee: FeePlanOut
    member_count: int
    active: bool  # False while switched off: no new fees, reminders, members or attendance
    created_at: datetime


# ---- enrollments ------------------------------------------------------------


class EnrollIn(Schema):
    member_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=500)]
    joined_on: date | None = None  # defaults to today (IST)
    fee_override_paise: PositivePaise | None = None


class EnrolledMember(Schema):
    id: uuid.UUID
    name: str
    phone: str


class EnrollmentUpdate(Schema):
    active: bool  # false = frozen in this group


class EnrollmentOut(Schema):
    id: uuid.UUID
    member: EnrolledMember
    joined_on: date
    left_on: date | None
    fee_override_paise: int | None
    active: bool


class GroupMemberOut(EnrollmentOut):
    owed_paise: int  # unpaid fees in this group (for the "has unpaid fees" filter)
