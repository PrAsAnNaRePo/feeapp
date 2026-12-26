import uuid
from datetime import date

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, str_enum
from app.models.enums import AttendanceStatus, SessionStatus


class ClassSession(IdMixin, TimestampMixin, Base):
    """One class day of a group. Created when attendance is first marked for that date."""

    __tablename__ = "class_sessions"
    __table_args__ = (UniqueConstraint("group_id", "held_on"),)

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id"))
    held_on: Mapped[date]
    status: Mapped[SessionStatus] = mapped_column(
        str_enum(SessionStatus), default=SessionStatus.HELD
    )

    records: Mapped[list["AttendanceRecord"]] = relationship(
        back_populates="session", lazy="raise", cascade="all, delete-orphan"
    )


class AttendanceRecord(IdMixin, Base):
    __tablename__ = "attendance_records"
    __table_args__ = (UniqueConstraint("session_id", "member_id"),)

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("class_sessions.id", ondelete="CASCADE")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("members.id"), index=True)
    status: Mapped[AttendanceStatus] = mapped_column(str_enum(AttendanceStatus))

    session: Mapped[ClassSession] = relationship(back_populates="records", lazy="raise")
