"""Create the platform owner's login for the /platform console, or reset its password.

    uv run python -m scripts.platform_admin you@example.com "Your Name"
    docker-compose exec api python -m scripts.platform_admin you@example.com "Your Name"

Asks for the password (at least 8 characters). Running it again for the same email sets a
new password.
"""

import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import PlatformAdmin


async def main(email: str, name: str, password: str) -> str:
    async with SessionLocal() as session:
        admin = await session.scalar(select(PlatformAdmin).where(PlatformAdmin.email == email))
        if admin:
            admin.password_hash = hash_password(password)
            action = "password changed"
        else:
            session.add(
                PlatformAdmin(email=email, name=name, password_hash=hash_password(password))
            )
            action = "created"
        await session.commit()
    return action


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    email, name = sys.argv[1].strip().lower(), sys.argv[2].strip()
    password = getpass.getpass("Password: ")
    if len(password) < 8 or password != getpass.getpass("Again: "):
        sys.exit("Passwords must match and be at least 8 characters.")
    print(f"{email}: {asyncio.run(main(email, name, password))}")
