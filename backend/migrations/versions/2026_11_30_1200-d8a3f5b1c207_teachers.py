"""teachers: a role on each login, and the groups each teacher marks attendance for

Every existing login is the center's owner.

Revision ID: d8a3f5b1c207
Revises: c6f2b8d4e913
Create Date: 2026-11-30 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8a3f5b1c207"
down_revision: str | Sequence[str] | None = "c6f2b8d4e913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "admins",
        sa.Column(
            "role",
            sa.Enum("owner", "teacher", name="role", native_enum=False, length=32),
            server_default="owner",
            nullable=False,
        ),
    )
    op.create_table(
        "teacher_groups",
        sa.Column("admin_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["admin_id"],
            ["admins.id"],
            name=op.f("fk_teacher_groups_admin_id_admins"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["groups.id"],
            name=op.f("fk_teacher_groups_group_id_groups"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("admin_id", "group_id", name=op.f("pk_teacher_groups")),
    )
    op.create_index(
        op.f("ix_teacher_groups_group_id"), "teacher_groups", ["group_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_teacher_groups_group_id"), table_name="teacher_groups")
    op.drop_table("teacher_groups")
    op.drop_column("admins", "role")
