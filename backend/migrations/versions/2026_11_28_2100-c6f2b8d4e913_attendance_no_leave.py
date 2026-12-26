"""attendance is present or absent only: existing 'leave' marks become 'absent'

Billing only ever counts 'present', so no amounts change.

Revision ID: c6f2b8d4e913
Revises: b4e7a9c1d352
Create Date: 2026-11-28 21:00:00

"""

from collections.abc import Sequence

from alembic import op

revision: str = "c6f2b8d4e913"
down_revision: str | Sequence[str] | None = "b4e7a9c1d352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("UPDATE attendance_records SET status = 'absent' WHERE status = 'leave'")


def downgrade() -> None:
    pass  # which absences were leaves isn't recorded; nothing to restore
