"""platform console: the owner's login, each center's subscription and its payments

No trial any more: every existing center becomes active, with its next payment due today.

Revision ID: e1b9c4d7a3f2
Revises: d8a3f5b1c207
Create Date: 2026-12-05 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1b9c4d7a3f2"
down_revision: str | Sequence[str] | None = "d8a3f5b1c207"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MODES = ("online", "cash", "upi_direct", "bank_transfer", "cheque")


def upgrade() -> None:
    op.execute("UPDATE organizations SET status = 'active' WHERE status IN ('trial', 'past_due')")
    op.add_column("organizations", sa.Column("contact_phone", sa.String(length=16)))
    op.add_column(
        "organizations",
        sa.Column("price_paise", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "organizations",
        sa.Column("next_due_on", sa.Date(), server_default=sa.func.current_date(), nullable=False),
    )
    op.alter_column("organizations", "next_due_on", server_default=None)

    op.create_table(
        "platform_admins",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_admins")),
        sa.UniqueConstraint("email", name=op.f("uq_platform_admins_email")),
    )
    op.create_table(
        "subscription_payments",
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("covers_from", sa.Date(), nullable=False),
        sa.Column("covers_to", sa.Date(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(*_MODES, name="paymentmode", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_subscription_payments_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_payments")),
    )
    op.create_index(
        op.f("ix_subscription_payments_org_id"), "subscription_payments", ["org_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_subscription_payments_org_id"), table_name="subscription_payments")
    op.drop_table("subscription_payments")
    op.drop_table("platform_admins")
    op.drop_column("organizations", "next_due_on")
    op.drop_column("organizations", "price_paise")
    op.drop_column("organizations", "contact_phone")
