"""Parents sign in with a one-time code emailed to the address a center keeps on the
student. There's no parent account: the email itself is who they are."""

from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, TimestampMixin


class ParentLoginCode(IdMixin, TimestampMixin, Base):
    __tablename__ = "parent_login_codes"

    email: Mapped[str] = mapped_column(String(254), index=True)  # lowercase
    code_hash: Mapped[str] = mapped_column(String(64))  # HMAC; the code itself isn't stored
    expires_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)
    used_at: Mapped[datetime | None]
