"""Promote an existing user to admin, for demo/bootstrap purposes.

There's no signup flow that grants admin (every registration defaults to
UserRole.USER - see models/orm_models.py) and no separate admin-creation
endpoint, by design: role changes are meant to go through an existing admin
via PATCH /admin/users/{id}. The very first admin has to come from somewhere
else, so this script fills that one-time gap directly against the database.

Usage (run from rag-hosted/, with the same env the api container uses):
    python scripts/create_admin.py user@example.com
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import select  # noqa: E402

from rag.database import get_db_context  # noqa: E402
from rag.models.orm_models import User, UserRole  # noqa: E402


async def main(email: str) -> None:
    async with get_db_context() as db:
        result = await db.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is None:
            print(f"No user with email {email!r} - register via the API/UI first.")
            sys.exit(1)
        if user.role == UserRole.ADMIN:
            print(f"{email} is already an admin.")
            return
        user.role = UserRole.ADMIN
        print(f"{email} is now an admin.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python scripts/create_admin.py <email>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1]))
