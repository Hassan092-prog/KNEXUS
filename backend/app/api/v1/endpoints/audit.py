"""Read-only organization-scoped audit log route."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, JsonValue
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_actor
from app.api.errors import APIProblem
from app.core.database import get_db
from app.models import AuditEvent
from app.schemas import ActorContext

router = APIRouter()

AuditAction = Literal[
    "auth.login.success",
    "auth.login.failure",
    "auth.logout",
    "document.upload",
    "document.delete",
    "query.ask",
]

_ADMIN_ROLES = frozenset({"orgadmin", "superadmin"})


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AuditEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    org_id: UUID
    actor_user_id: UUID | None = None
    actor_email: str | None = None
    action: AuditAction
    target_type: str | None = None
    target_id: UUID | None = None
    ip: str | None = None
    details: dict[str, JsonValue]
    created_at: AwareDatetime


class AuditEventList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AuditEventItem]
    next_before: AwareDatetime | None = None


@router.get("/audit", response_model=AuditEventList, summary="List organization audit events")
async def list_audit_events(
    limit: int = Query(default=50, ge=1, le=100),
    before: AwareDatetime | None = Query(default=None),
    action: AuditAction | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
    actor: ActorContext = Depends(get_current_actor),
) -> AuditEventList:
    if not _ADMIN_ROLES.intersection(actor.effective_roles):
        raise APIProblem(
            403,
            "FORBIDDEN",
            "Audit logs require organization administrator privileges.",
        )

    filters = [AuditEvent.org_id == actor.org_id]
    if before is not None:
        filters.append(AuditEvent.created_at < _to_utc(before))
    if action is not None:
        filters.append(AuditEvent.action == action)

    rows = (
        await session.execute(
            select(AuditEvent)
            .where(*filters)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .limit(limit + 1)
        )
    ).scalars().all()

    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = [
        AuditEventItem(
            id=row.id,
            org_id=row.org_id,
            actor_user_id=row.actor_user_id,
            actor_email=row.actor_email,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            ip=row.ip,
            details=row.details or {},
            created_at=_to_utc(row.created_at),
        )
        for row in page_rows
    ]
    next_before = items[-1].created_at if has_more and items else None
    return AuditEventList(items=items, next_before=next_before)
