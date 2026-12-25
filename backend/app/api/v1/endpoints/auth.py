"""Cookie-backed server-side session authentication routes."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import reject_caller_supplied_identity
from app.api.errors import APIProblem
from app.core.auth import (
    SESSION_COOKIE_NAME,
    clear_session_cookie,
    client_ip_from_request,
    dummy_password_hash,
    generate_session_token,
    hash_session_token,
    login_rate_limiter,
    resolve_session_user,
    set_session_cookie,
    verify_password,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.demo_identity import expand_effective_roles
from app.models import AuthSession, Organization, User
from app.schemas import Role
from app.services import audit

router = APIRouter()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_slug: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
    password: str = Field(min_length=1, max_length=1024)


class AuthUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    email: str
    full_name: str
    role: Role
    effective_roles: list[Role]


class LoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user: AuthUser
    expires_at: AwareDatetime


def _build_auth_user(user: User) -> AuthUser:
    return AuthUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        effective_roles=expand_effective_roles(user.role),
    )


@router.post("/login", response_model=LoginResponse, summary="Authenticate with email and password")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    reject_caller_supplied_identity(request)
    client_ip = client_ip_from_request(request)
    normalized_email = payload.email.lower()

    org = (
        await db.execute(
            select(Organization).where(Organization.slug == payload.organization_slug)
        )
    ).scalar_one_or_none()

    try:
        login_rate_limiter.check_allowed(client_ip, normalized_email)
    except APIProblem:
        if org is not None:
            await audit.record(
                db,
                org_id=org.id,
                actor=None,
                actor_email=normalized_email,
                action="auth.login.failure",
                ip=client_ip,
                details={"reason": "rate_limited"},
            )
            await db.commit()
        raise

    user: User | None = None
    if org is not None:
        user = (
            await db.execute(
                select(User).where(
                    User.org_id == org.id,
                    func.lower(User.email) == normalized_email,
                )
            )
        ).scalar_one_or_none()

    candidate_hash = (
        user.password_hash
        if (user is not None and user.password_hash is not None)
        else dummy_password_hash()
    )
    password_ok = verify_password(candidate_hash, payload.password)

    if (
        org is None
        or not org.is_active
        or user is None
        or not user.is_active
        or user.password_hash is None
        or not password_ok
    ):
        login_rate_limiter.record_failure(client_ip, normalized_email)
        if org is not None:
            await audit.record(
                db,
                org_id=org.id,
                actor=None,
                actor_email=normalized_email,
                action="auth.login.failure",
                target_type="user" if user is not None else None,
                target_id=user.id if user is not None else None,
                ip=client_ip,
                details={"reason": "invalid_credentials"},
            )
            await db.commit()
        raise APIProblem(
            401,
            "INVALID_CREDENTIALS",
            "Invalid organization, email, or password.",
        )

    login_rate_limiter.reset_key(client_ip, normalized_email)
    raw_token = generate_session_token()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.SESSION_TTL_MINUTES)

    auth_session = AuthSession(
        org_id=org.id,
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        created_at=now,
        expires_at=expires_at,
        last_seen_at=now,
        revoked_at=None,
    )
    db.add(auth_session)
    await db.flush()
    await audit.record(
        db,
        org_id=org.id,
        actor=user,
        action="auth.login.success",
        target_type="auth_session",
        target_id=auth_session.id,
        ip=client_ip,
        details={"role": user.role},
    )
    await db.commit()

    set_session_cookie(response, raw_token)
    return LoginResponse(user=_build_auth_user(user), expires_at=expires_at)


@router.post("/logout", status_code=204, summary="Revoke the current session")
async def logout(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    reject_caller_supplied_identity(request)
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        now = datetime.now(timezone.utc)
        token_hash = hash_session_token(raw_token)
        row = (
            await db.execute(
                select(AuthSession, User, Organization)
                .join(
                    User,
                    and_(
                        AuthSession.org_id == User.org_id,
                        AuthSession.user_id == User.id,
                    ),
                )
                .join(Organization, Organization.id == User.org_id)
                .where(AuthSession.token_hash == token_hash)
                .execution_options(populate_existing=True)
            )
        ).first()
        if row is not None:
            auth_session, user, _org = row
            if auth_session.revoked_at is None:
                await db.execute(
                    update(AuthSession)
                    .where(
                        AuthSession.token_hash == token_hash,
                        AuthSession.revoked_at.is_(None),
                    )
                    .values(revoked_at=now)
                )
                await audit.record(
                    db,
                    org_id=auth_session.org_id,
                    actor=user,
                    action="auth.logout",
                    target_type="auth_session",
                    target_id=auth_session.id,
                    ip=client_ip_from_request(request),
                    details={},
                )
                await db.commit()

    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


@router.get("/me", response_model=AuthUser, summary="Get the authenticated user")
async def me(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthUser:
    reject_caller_supplied_identity(request)
    _, user = await resolve_session_user(db, request.cookies.get(SESSION_COOKIE_NAME))
    return _build_auth_user(user)
