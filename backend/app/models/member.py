import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import CustomFieldType


class CustomFieldDef(IdMixin, TimestampMixin, Base):
    """Org-defined extra columns for members (e.g. "School", "Roll no")."""

    __tablename__ = "custom_field_defs"
    __table_args__ = (UniqueConstraint("org_id", "key"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    type: Mapped[CustomFieldType] = mapped_column(str_enum(CustomFieldType))
    options: Mapped[list[str] | None] = mapped_column(JSON)
    required: Mapped[bool] = mapped_column(default=False)
    position: Mapped[int] = mapped_column(default=0)


class Member(IdMixin, TimestampMixin, Base):
    """A student. `email` is the parent's: they sign in to the parents' page with it."""

    __tablename__ = "members"
    __table_args__ = (
        Index("ix_members_org_branch", "org_id", "branch_id"),
        Index("ix_members_org_phone", "org_id", "phone"),
        Index("ix_members_email", "email"),
    )

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id"))

    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(16))  # E.164, e.g. +919876543210
    guardian_name: Mapped[str | None] = mapped_column(String(120))
    guardian_phone: Mapped[str | None] = mapped_column(String(16))
    email: Mapped[str | None] = mapped_column(String(254))  # the parent's; stored lowercase
    custom_fields: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Center attests (via ToS) that parents agreed to WhatsApp messages.
    wa_opt_in: Mapped[bool] = mapped_column(default=True)
    archived_at: Mapped[datetime | None]

    enrollments: Mapped[list["Enrollment"]] = relationship(  # noqa: F821
        back_populates="member", lazy="raise"
    )
