import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Branch


async def generate_invoice_prefix(session: AsyncSession, org_id: uuid.UUID, name: str) -> str:
    """Derive a short unique prefix from the branch name: "Anna Nagar" -> "AN", then "AN2"..."""
    taken = set(
        (await session.scalars(select(Branch.invoice_prefix).where(Branch.org_id == org_id))).all()
    )
    words = re.findall(r"[A-Za-z0-9]+", name.upper())
    if len(words) >= 2:
        base = "".join(w[0] for w in words)[:3]
    elif words:
        base = words[0][:3]
    else:
        base = "BR"
    if base not in taken:
        return base
    for i in range(2, 1000):
        candidate = f"{base[: 4 - len(str(i))]}{i}"
        if candidate not in taken:
            return candidate
    raise RuntimeError("could not generate a unique invoice prefix")
