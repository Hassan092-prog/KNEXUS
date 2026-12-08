"""Append-only audit event recording service."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AUDIT_ACTION_VALUES, AuditEvent, User
from app.schemas import ActorContext

_ALLOWED_ACTIONS = frozenset(AUDIT_ACTION_VALUES)

# Defense-in-depth denylist: sensitive fields and chunk content must never enter audit details.
_FORBIDDEN_DETAIL_KEYS = frozenset({
    "password",
    "password_hash",
    "passwd",
    "secret",
    "token",
    "raw_token",
    "token_hash",
    "session_token",
    "cookie",
    "cookies",
    "set_cookie",
    "csrf",
    "x_knexus_csrf",
    "authorization",
    "api_key",
    "chunk_text",
    "content",
    "excerpt",
})


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {
            str(k): _sanitize_value(v)
            for k, v in value.items()
            if str(k).strip().lower().replace("-", "_") not in _FORBIDDEN_DETAIL_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    return value


def sanitize_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Strip sensitive keys and normalize values to JSONB-safe primitives."""
    if not details:
        return {}
    cleaned = _sanitize_value(dict(details))
    return cleaned if isinstance(cleaned, dict) else {}


async def record(
    session: AsyncSession,
    *,
    org_id: UUID,
    actor: ActorContext | User | None,
    action: str,
    target_type: str | None = None,
    target_id: UUID | None = None,
    ip: str | None = None,
    details: dict[str, Any] | None = None,
    actor_email: str | None = None,
) -> AuditEvent:
    """Insert an audit event within the caller's open database transaction."""
    if action not in _ALLOWED_ACTIONS:
        raise ValueError(f"Unsupported audit action: {action!r}")

    actor_user_id: UUID | None = None
    resolved_email: str | None = actor_email

    if isinstance(actor, User):
        actor_user_id = actor.id
        if resolved_email is None:
            resolved_email = actor.email
    elif actor is not None:
        actor_user_id = actor.user_id
        if resolved_email is None:
            resolved_email = getattr(actor, "email", None)
        if resolved_email is None and hasattr(session, "get"):
            db_user = await session.get(User, actor_user_id)
            if db_user is not None:
                resolved_email = db_user.email

    if isinstance(resolved_email, str):
        resolved_email = resolved_email.strip() or None

    event = AuditEvent(
        id=uuid4(),
        org_id=org_id,
        actor_user_id=actor_user_id,
        actor_email=resolved_email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        ip=ip,
        details=sanitize_details(details),
        created_at=datetime.now(timezone.utc),
    )
    session.add(event)
    if hasattr(session, "flush"):
        await session.flush()
    return event
