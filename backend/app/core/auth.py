"""Server-side opaque session tokens, Argon2id password hashing, and rate limiting."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import secrets
import threading
import time
from typing import Callable

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request, Response
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import APIProblem
from app.core.config import settings
from app.models import AuthSession, Organization, User

SESSION_COOKIE_NAME = "knexus_session"
CSRF_HEADER_NAME = "X-KNEXUS-CSRF"
CSRF_HEADER_VALUE = "1"
LOGIN_WINDOW_SECONDS = 15 * 60
MAX_FAILED_LOGIN_ATTEMPTS = 5
MIN_PASSWORD_LENGTH = 12

_PASSWORD_HASHER = PasswordHasher(type=Type.ID)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return bool(_PASSWORD_HASHER.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    """Return a valid Argon2id hash used to equalize unknown-user login timing."""
    return _PASSWORD_HASHER.hash("knexus-dummy-timing-password-never-used")


def generate_session_token() -> str:
    """Generate a high-entropy opaque session token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of an opaque session token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def to_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def set_session_cookie(response: Response, raw_token: str) -> None:
    """Set the HttpOnly server-side session cookie on an HTTP response."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=settings.SESSION_TTL_MINUTES * 60,
        path="/",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )


def clear_session_cookie(response: Response) -> None:
    """Expire the session cookie on an HTTP response."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
    )


class LoginRateLimiter:
    """In-memory sliding-window rate limiter keyed by (client_ip, email)."""

    def __init__(
        self,
        *,
        max_attempts: int = MAX_FAILED_LOGIN_ATTEMPTS,
        window_seconds: float = LOGIN_WINDOW_SECONDS,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._time_fn = time_fn
        self._lock = threading.Lock()
        self._failures: dict[tuple[str, str], deque[float]] = {}

    def _prune_key(self, key: tuple[str, str], now: float) -> deque[float]:
        cutoff = now - self._window_seconds
        attempts = self._failures.get(key)
        if attempts is None:
            return deque()
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        if not attempts:
            self._failures.pop(key, None)
            return deque()
        return attempts

    def _prune_all(self, now: float) -> None:
        cutoff = now - self._window_seconds
        stale = [
            key
            for key, attempts in self._failures.items()
            if not attempts or attempts[-1] <= cutoff
        ]
        for key in stale:
            self._failures.pop(key, None)

    def check_allowed(self, client_ip: str, email: str) -> None:
        key = (client_ip, email.strip().lower())
        with self._lock:
            now = self._time_fn()
            attempts = self._prune_key(key, now)
            if len(attempts) >= self._max_attempts:
                raise APIProblem(
                    429,
                    "TOO_MANY_ATTEMPTS",
                    "Too many failed login attempts. Please try again later.",
                )

    def record_failure(self, client_ip: str, email: str) -> None:
        key = (client_ip, email.strip().lower())
        with self._lock:
            now = self._time_fn()
            if len(self._failures) > 10000:
                self._prune_all(now)
            attempts = self._prune_key(key, now)
            attempts.append(now)
            self._failures[key] = attempts

    def reset_key(self, client_ip: str, email: str) -> None:
        key = (client_ip, email.strip().lower())
        with self._lock:
            self._failures.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


login_rate_limiter = LoginRateLimiter()


async def resolve_session_user(
    db: AsyncSession,
    raw_token: str | None,
    *,
    now: datetime | None = None,
) -> tuple[AuthSession, User]:
    """Load an active, unrevoked, unexpired session and its active user/org."""
    if not raw_token:
        raise APIProblem(401, "UNAUTHENTICATED", "Authentication is required.")

    current_time = now or datetime.now(timezone.utc)
    token_hash = hash_session_token(raw_token)
    stmt = (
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
    row = (await db.execute(stmt)).first()
    if row is None:
        raise APIProblem(401, "UNAUTHENTICATED", "Authentication is required.")

    auth_session, user, org = row
    if auth_session.revoked_at is not None:
        raise APIProblem(401, "UNAUTHENTICATED", "Authentication is required.")
    if to_utc(auth_session.expires_at) <= current_time:
        raise APIProblem(401, "UNAUTHENTICATED", "Authentication is required.")
    if not user.is_active or not org.is_active:
        raise APIProblem(401, "UNAUTHENTICATED", "Authentication is required.")

    auth_session.last_seen_at = current_time
    await db.commit()
    return auth_session, user


def client_ip_from_request(request: Request) -> str:
    """Return the client IP resolved by uvicorn's trusted proxy handling (FORWARDED_ALLOW_IPS).

    Do not parse X-Forwarded-For directly in app code; uvicorn only rewrites
    request.client.host when the peer IP matches FORWARDED_ALLOW_IPS (never "*").
    """
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
