"""What a center spends (rent, salaries, bills...). Owners only; no approvals, no receipts."""

import uuid
from datetime import date

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin

# Every new center starts with these; owners rename, add and remove them in Settings.
DEFAULT_EXPENSE_CATEGORIES = [
    "Rent",
    "Salaries",
    "Electricity",
    "Water",
    "Internet & phone",
    "Books & stationery",
    "Repairs & maintenance",
    "Marketing",
    "Other",
]


class ExpenseCategory(IdMixin, TimestampMixin, Base):
    __tablename__ = "expense_categories"
    __table_args__ = (UniqueConstraint("org_id", "name"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))


class Expense(IdMixin, TimestampMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_org_spent_on", "org_id", "spent_on"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))
    # A category in use can't be removed, so this never dangles.
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("expense_categories.id"))
    title: Mapped[str] = mapped_column(String(120))
    amount_paise: Mapped[int]
    spent_on: Mapped[date]
    description: Mapped[str | None] = mapped_column(String(1000))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"))

    category: Mapped[ExpenseCategory] = relationship(lazy="raise")
