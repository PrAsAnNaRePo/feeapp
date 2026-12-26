"""groups: archive becomes a reversible active/inactive switch

archived_at -> inactive_since (still set means inactive). Finished pauses are kept in
`pauses` so billing can skip the periods a group was off.

Revision ID: 8a1f3c6d2b90
Revises: 5c2d8e4f1a77
Create Date: 2026-11-28 19:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8a1f3c6d2b90"
down_revision: str | Sequence[str] | None = "5c2d8e4f1a77"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("groups", "archived_at", new_column_name="inactive_since")
    op.add_column(
        "groups", sa.Column("pauses", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
    )


def downgrade() -> None:
    op.drop_column("groups", "pauses")
    op.alter_column("groups", "inactive_since", new_column_name="archived_at")
