"""Run the API on a local SQLite file - no Postgres or Docker needed.

    uv run python -m scripts.dev_sqlite

shortcut: dev-only; tables come from the models (no migrations), delete dev.db after
model changes. Use Postgres + Alembic once Colima is up.
"""

import asyncio
import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./dev.db")

import uvicorn  # noqa: E402

from app.core.db import engine  # noqa: E402
from app.models import Base  # noqa: E402


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


if __name__ == "__main__":
    asyncio.run(create_tables())
    uvicorn.run("app.main:app", port=8000, reload=False)
