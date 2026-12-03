"""CLI to set a user password hash without passing secrets via argv or env."""
from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from typing import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import MIN_PASSWORD_LENGTH, hash_password
from app.models import Organization, User


async def set_user_password(
    session: AsyncSession,
    *,
    org_slug: str,
    email: str,
    password: str,
) -> User:
    """Validate password length and persist an Argon2id password_hash for a user."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )

    slug = org_slug.strip()
    normalized_email = email.strip().lower()
    org = (
        await session.execute(select(Organization).where(Organization.slug == slug))
    ).scalar_one_or_none()
    if org is None:
        raise LookupError(f"Organization not found for slug {slug!r}.")

    user = (
        await session.execute(
            select(User).where(
                User.org_id == org.id,
                func.lower(User.email) == normalized_email,
            )
        )
    ).scalar_one_or_none()
    if user is None:
        raise LookupError(
            f"User {normalized_email!r} not found in organization {slug!r}."
        )

    user.password_hash = hash_password(password)
    await session.flush()
    return user


async def _run(org_slug: str, email: str, password: str) -> None:
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        user = await set_user_password(
            session, org_slug=org_slug, email=email, password=password
        )
        await session.commit()
        print(f"Updated password for {user.email} in organization {org_slug.strip()}.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Set a user password via interactive prompt (no argv/env secrets)."
    )
    parser.add_argument("--org-slug", required=True, help="Target organization slug")
    parser.add_argument("--email", required=True, help="Target user email")
    args = parser.parse_args(argv)

    password = getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(
            f"Error: Password must be at least {MIN_PASSWORD_LENGTH} characters long.",
            file=sys.stderr,
        )
        return 1

    try:
        asyncio.run(_run(args.org_slug, args.email, password))
    except (ValueError, LookupError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
