import re
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Organization
from app.models.base import utcnow as utc_now  # noqa: F401  (re-exported for routers)
from app.models.enums import OrgStatus

# India has no DST, so a fixed offset is exact.
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def in_pause(pauses: list[list[str]], day: date) -> bool:
    """True if `day` falls strictly inside a finished pause ([off, on] ISO dates). The days
    it was switched off and back on still count as active."""
    return any(date.fromisoformat(a) < day < date.fromisoformat(b) for a, b in pauses)


def not_suspended(org_id_column):
    """Filter for rows whose center isn't suspended. Automatic jobs (billing, links,
    reminders) skip suspended centers; they pick up again once it's reactivated."""
    return org_id_column.not_in(
        select(Organization.id).where(Organization.status == OrgStatus.SUSPENDED)
    )


def today_ist() -> date:
    return datetime.now(UTC).astimezone(IST).date()


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def conflict(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail)


def unprocessable(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail)


async def get_owned[M](
    session: AsyncSession, model: type[M], obj_id: uuid.UUID, org_id: uuid.UUID, what: str
) -> M:
    """Fetch a tenant-owned row, or 404. Other orgs' rows are indistinguishable from missing."""
    obj = await session.scalar(
        select(model).where(model.id == obj_id, model.org_id == org_id)  # type: ignore[attr-defined]
    )
    if obj is None:
        raise not_found(what)
    return obj


def reject_nulls(data: dict[str, Any], non_nullable: set[str]) -> None:
    """PATCH bodies may send null to clear optional fields, never required ones."""
    bad = sorted(k for k in non_nullable if k in data and data[k] is None)
    if bad:
        raise unprocessable(f"{', '.join(bad)} cannot be null")


def slugify(text: str, max_len: int = 50) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:max_len].strip("-")
    return slug or "center"


def random_suffix(n: int = 4) -> str:
    return secrets.token_hex(n // 2 + 1)[:n]
