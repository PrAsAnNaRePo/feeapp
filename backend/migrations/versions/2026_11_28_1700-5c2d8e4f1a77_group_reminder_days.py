"""reminders become days of the month, per group only

Branch-wide reminders and the "N days before/after" rules are gone. Existing rules are
deleted (notification history keeps its rows; their rule_id is set to NULL).

Revision ID: 5c2d8e4f1a77
Revises: 3b7e1c2a9d41
Create Date: 2026-11-28 17:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c2d8e4f1a77"
down_revision: str | Sequence[str] | None = "3b7e1c2a9d41"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM reminder_rules")
    op.drop_constraint(
        op.f("uq_reminder_rules_branch_id_group_id_anchor_offset_days"),
        "reminder_rules",
        type_="unique",
    )
    op.drop_constraint(op.f("ck_reminder_rules_offset_range"), "reminder_rules", type_="check")
    op.drop_column("reminder_rules", "anchor")
    op.drop_column("reminder_rules", "offset_days")
    op.drop_column("reminder_rules", "enabled")
    op.add_column("reminder_rules", sa.Column("day", sa.Integer(), nullable=False))
    op.alter_column("reminder_rules", "group_id", existing_type=sa.Uuid(), nullable=False)
    op.create_unique_constraint(
        op.f("uq_reminder_rules_group_id_day"), "reminder_rules", ["group_id", "day"]
    )
    op.create_check_constraint(
        op.f("ck_reminder_rules_day_range"), "reminder_rules", "day BETWEEN 1 AND 28"
    )


def downgrade() -> None:
    op.execute("DELETE FROM reminder_rules")
    op.drop_constraint(op.f("ck_reminder_rules_day_range"), "reminder_rules", type_="check")
    op.drop_constraint(op.f("uq_reminder_rules_group_id_day"), "reminder_rules", type_="unique")
    op.alter_column("reminder_rules", "group_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_column("reminder_rules", "day")
    op.add_column("reminder_rules", sa.Column("enabled", sa.Boolean(), nullable=False))
    op.add_column("reminder_rules", sa.Column("offset_days", sa.Integer(), nullable=False))
    op.add_column("reminder_rules", sa.Column("anchor", sa.String(32), nullable=False))
    op.create_check_constraint(
        op.f("ck_reminder_rules_offset_range"), "reminder_rules", "offset_days BETWEEN -60 AND 90"
    )
    op.create_unique_constraint(
        op.f("uq_reminder_rules_branch_id_group_id_anchor_offset_days"),
        "reminder_rules",
        ["branch_id", "group_id", "anchor", "offset_days"],
    )
