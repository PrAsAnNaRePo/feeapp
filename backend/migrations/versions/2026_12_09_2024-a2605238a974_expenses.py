"""expenses: what a center spends, in categories it manages (seeded for every center)

Revision ID: a2605238a974
Revises: 03c37f0a1170
Create Date: 2026-12-09 20:24:00

"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "a2605238a974"
down_revision: str | Sequence[str] | None = "03c37f0a1170"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# A copy, not an import: a migration must not change when app code does.
_DEFAULTS = [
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


def upgrade() -> None:
    categories = op.create_table(
        "expense_categories",
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_expense_categories_org_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_categories")),
        sa.UniqueConstraint("org_id", "name", name=op.f("uq_expense_categories_org_id_name")),
    )
    op.create_index(
        op.f("ix_expense_categories_org_id"), "expense_categories", ["org_id"], unique=False
    )
    op.create_table(
        "expenses",
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("spent_on", sa.Date(), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branches.id"], name=op.f("fk_expenses_branch_id_branches")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["expense_categories.id"],
            name=op.f("fk_expenses_category_id_expense_categories"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["admins.id"], name=op.f("fk_expenses_created_by_id_admins")
        ),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organizations.id"], name=op.f("fk_expenses_org_id_organizations")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expenses")),
    )
    op.create_index("ix_expenses_org_spent_on", "expenses", ["org_id", "spent_on"], unique=False)

    now = datetime.now(UTC)
    org_ids = op.get_bind().execute(sa.text("SELECT id FROM organizations")).scalars().all()
    rows = [
        {"id": uuid.uuid4(), "org_id": oid, "name": n, "created_at": now, "updated_at": now}
        for oid in org_ids
        for n in _DEFAULTS
    ]
    if rows:
        op.bulk_insert(categories, rows)


def downgrade() -> None:
    op.drop_index("ix_expenses_org_spent_on", table_name="expenses")
    op.drop_table("expenses")
    op.drop_index(op.f("ix_expense_categories_org_id"), table_name="expense_categories")
    op.drop_table("expense_categories")
