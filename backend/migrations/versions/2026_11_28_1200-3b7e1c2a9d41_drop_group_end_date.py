"""drop group end date

Revision ID: 3b7e1c2a9d41
Revises: 692019d9b663
Create Date: 2026-11-28 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3b7e1c2a9d41"
down_revision: str | Sequence[str] | None = "692019d9b663"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("groups", "end_date")


def downgrade() -> None:
    op.add_column("groups", sa.Column("end_date", sa.Date(), nullable=True))
