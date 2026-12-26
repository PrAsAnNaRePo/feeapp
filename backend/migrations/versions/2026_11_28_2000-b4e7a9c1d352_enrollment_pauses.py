"""enrollments: freezing a member keeps their place; finished freezes are kept

Revision ID: b4e7a9c1d352
Revises: 8a1f3c6d2b90
Create Date: 2026-11-28 20:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4e7a9c1d352"
down_revision: str | Sequence[str] | None = "8a1f3c6d2b90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "enrollments",
        sa.Column("pauses", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("enrollments", "pauses")
