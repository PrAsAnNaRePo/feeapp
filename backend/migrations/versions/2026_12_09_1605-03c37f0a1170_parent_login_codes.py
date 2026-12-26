"""parents' page: one-time sign-in codes, and members' (parent's) email lowercased + indexed

Revision ID: 03c37f0a1170
Revises: e1b9c4d7a3f2
Create Date: 2026-12-09 16:05:48

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "03c37f0a1170"
down_revision: str | Sequence[str] | None = "e1b9c4d7a3f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE members SET email = lower(email) WHERE email IS NOT NULL")
    op.create_index("ix_members_email", "members", ["email"], unique=False)
    op.create_table(
        "parent_login_codes",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parent_login_codes")),
    )
    op.create_index(
        op.f("ix_parent_login_codes_email"), "parent_login_codes", ["email"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_parent_login_codes_email"), table_name="parent_login_codes")
    op.drop_table("parent_login_codes")
    op.drop_index("ix_members_email", table_name="members")
