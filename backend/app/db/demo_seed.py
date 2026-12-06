"""Explicit idempotent seed for the server-owned synthetic demo organization and users."""
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.demo_identity import build_demo_actor
from app.schemas import ActorContext
from app.models import Organization, User

_DEMO_ORG_NAME = "KNEXUS Demo Organization"
_DEMO_ORG_SLUG = "knexus-demo"
_DEMO_EMAIL = "demo@knexus.invalid"
_DEMO_FULL_NAME = "KNEXUS Demo User"

_DEMO_EMPLOYEE_USER_ID = UUID("00000000-0000-4000-8000-000000000033")
_DEMO_EMPLOYEE_EMAIL = "employee@knexus.invalid"
_DEMO_EMPLOYEE_FULL_NAME = "KNEXUS Demo Employee"

_DEMO_MANAGER_USER_ID = UUID("00000000-0000-4000-8000-000000000034")
_DEMO_MANAGER_EMAIL = "manager@knexus.invalid"
_DEMO_MANAGER_FULL_NAME = "KNEXUS Demo Manager"


class DemoSeedConflictError(RuntimeError):
    """A reserved demo UUID already belongs to a different persisted record."""


def build_demo_users() -> tuple[User, User, User]:
    """Build the three synthetic demo users (orgadmin, employee, manager) without password hashes."""
    actor = build_demo_actor()
    return (
        User(
            id=actor.user_id,
            org_id=actor.org_id,
            email=_DEMO_EMAIL,
            full_name=_DEMO_FULL_NAME,
            role="orgadmin",
            is_active=True,
            is_demo=True,
        ),
        User(
            id=_DEMO_EMPLOYEE_USER_ID,
            org_id=actor.org_id,
            email=_DEMO_EMPLOYEE_EMAIL,
            full_name=_DEMO_EMPLOYEE_FULL_NAME,
            role="employee",
            is_active=True,
            is_demo=True,
        ),
        User(
            id=_DEMO_MANAGER_USER_ID,
            org_id=actor.org_id,
            email=_DEMO_MANAGER_EMAIL,
            full_name=_DEMO_MANAGER_FULL_NAME,
            role="manager",
            is_active=True,
            is_demo=True,
        ),
    )


def build_demo_records() -> tuple[Organization, User]:
    """Build synthetic rows with IDs matching the canonical actor fixture."""
    actor = build_demo_actor()
    orgadmin_user = build_demo_users()[0]
    return (
        Organization(
            id=actor.org_id, name=_DEMO_ORG_NAME, slug=_DEMO_ORG_SLUG, is_active=True
        ),
        orgadmin_user,
    )


async def seed_demo_identity(session: AsyncSession) -> ActorContext:
    """Add the reserved demo organization and synthetic demo users inside the caller's transaction.

    This function only flushes. The caller controls commit/rollback and must
    invoke it explicitly; application startup never seeds records implicitly.
    """
    actor = build_demo_actor()
    organization_seed, _ = build_demo_records()
    user_seeds = build_demo_users()

    organization = await session.get(Organization, actor.org_id)
    if organization is None:
        session.add(organization_seed)
        await session.flush()
    elif (
        organization.slug != _DEMO_ORG_SLUG
        or organization.name != _DEMO_ORG_NAME
        or not organization.is_active
    ):
        raise DemoSeedConflictError("Reserved demo organization ID is already in use")

    for user_seed in user_seeds:
        user = await session.get(User, user_seed.id)
        if user is None:
            session.add(user_seed)
            await session.flush()
        elif (
            user.org_id != user_seed.org_id
            or user.role != user_seed.role
            or not user.is_demo
            or not user.is_active
        ):
            raise DemoSeedConflictError("Reserved demo user ID is already in use")

    return actor


async def main() -> None:
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        await seed_demo_identity(session)
        await session.commit()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
