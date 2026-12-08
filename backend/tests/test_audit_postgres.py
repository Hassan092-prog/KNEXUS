"""Disposable PostgreSQL 16 integration tests for append-only audit logging and migration 0003."""
from __future__ import annotations

import asyncio
from io import BytesIO
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from docx import Document as WordDocument
from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_generation_service, get_retrieval_service
from app.core import auth as auth_core
from app.core.config import settings
from app.core.database import get_db
from app.db.set_password import set_user_password
from app.main import app
from app.models import AuditEvent, Document, DocumentChunk, Embedding, Organization, User
from app.schemas import GenerationResult
from app.services import audit
from app.services.ingestion.embedding import FakeEmbedder
from app.services.retrieval.service import RetrievalService
from tests.postgres_guard import guard_disposable_database_url
from tests.test_persistence_postgres import _assert_pg_constraint

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _make_docx(text_body: str = "Quarterly compliance report requires retention.") -> bytes:
    doc = WordDocument()
    doc.add_paragraph(text_body)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _guard_audit_database_url() -> str:
    if os.environ.get("KNEXUS_VERIFY_EXPECTED_DATABASE_URL"):
        return guard_disposable_database_url()

    url = os.environ.get("KNEXUS_AUDIT_TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("KNEXUS_AUDIT_TEST_DATABASE_URL or DATABASE_URL must be set")
    parsed = urlsplit(url)
    if parsed.scheme != "postgresql+asyncpg":
        raise RuntimeError(f"Expected postgresql+asyncpg scheme, got {parsed.scheme!r}")
    if parsed.hostname != "127.0.0.1":
        raise RuntimeError(f"Expected loopback 127.0.0.1 host, got {parsed.hostname!r}")
    if parsed.port == 5435 or not parsed.port:
        raise RuntimeError(f"Refusing protected or missing port: {parsed.port!r}")
    db_name = (parsed.path or "").lstrip("/")
    if not db_name.startswith("knx_test_"):
        raise RuntimeError(f"Refusing non-disposable DB name: {db_name!r}")
    username = parsed.username or ""
    if not username.startswith("knx_user_"):
        raise RuntimeError(f"Refusing non-disposable DB user: {username!r}")
    return url


@pytest_asyncio.fixture
async def pg_engine():
    enabled = os.environ.get("KNEXUS_ENABLE_DISPOSABLE_PG_TESTS") or os.environ.get(
        "KNEXUS_ENABLE_AUDIT_PG_TESTS"
    )
    if enabled not in ("1", "true", "TRUE", "yes", "YES"):
        pytest.skip(
            "Disposable PostgreSQL test skipped; set KNEXUS_ENABLE_DISPOSABLE_PG_TESTS=1 or KNEXUS_ENABLE_AUDIT_PG_TESTS=1"
        )
    url = _guard_audit_database_url()
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        yield engine
    finally:
        await engine.dispose()


class _FakeGen:
    provider = "fake"
    model = "fake"

    async def generate(self, request):
        if not request.evidence:
            return GenerationResult(
                answer=None, cited_ids=[], abstained=True, abstention_reason="No evidence"
            )
        return GenerationResult(
            answer=f"Answer from {request.evidence[0].document_title} [1].",
            cited_ids=[request.evidence[0].citation_id],
            abstained=False,
            abstention_reason=None,
        )


@pytest.mark.asyncio
async def test_postgres_audit_events_append_only_triggers_and_constraints(pg_engine):
    Session = async_sessionmaker(pg_engine, expire_on_commit=False)
    suffix = uuid4().hex[:8]
    org_id = uuid4()

    async with Session() as s:
        s.add(Organization(id=org_id, name="Audit Trigger Org", slug=f"audit-trig-{suffix}"))
        await s.flush()
        ev = await audit.record(
            s,
            org_id=org_id,
            actor=None,
            actor_email="nobody@example.invalid",
            action="auth.login.failure",
            ip="127.0.0.1",
            details={"reason": "invalid_credentials"},
        )
        await s.commit()
        ev_id = ev.id

    # Invalid action rejected by CHECK constraint
    async with Session() as s:
        s.add(
            AuditEvent(
                id=uuid4(),
                org_id=org_id,
                action="invalid.action",
                details={},
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            await s.commit()
        _assert_pg_constraint(exc_info.value, "23514", "ck_audit_events_action")

    # UPDATE (matching row and 0-row) must raise
    for where_clause in ("id = :id", "false"):
        async with Session() as s:
            with pytest.raises(DBAPIError) as exc_info:
                await s.execute(
                    text(f"UPDATE audit_events SET action = 'auth.logout' WHERE {where_clause}"),
                    {"id": ev_id} if ":id" in where_clause else {},
                )
            assert "append-only" in str(exc_info.value).lower()
            await s.rollback()

    # DELETE (matching row and 0-row) must raise
    for where_clause in ("id = :id", "false"):
        async with Session() as s:
            with pytest.raises(DBAPIError) as exc_info:
                await s.execute(
                    text(f"DELETE FROM audit_events WHERE {where_clause}"),
                    {"id": ev_id} if ":id" in where_clause else {},
                )
            assert "append-only" in str(exc_info.value).lower()
            await s.rollback()

    # TRUNCATE statement trigger must raise
    async with Session() as s:
        with pytest.raises(DBAPIError) as exc_info:
            await s.execute(text("TRUNCATE TABLE audit_events"))
        assert "append-only" in str(exc_info.value).lower()
        await s.rollback()

    # Verify the original event remained untouched
    async with Session() as s:
        persisted = await s.get(AuditEvent, ev_id)
        assert persisted is not None
        assert persisted.action == "auth.login.failure"


@pytest.mark.asyncio
async def test_postgres_audit_end_to_end_events_rbac_isolation_and_pagination(
    pg_engine, monkeypatch, tmp_path
):
    Session = async_sessionmaker(pg_engine, expire_on_commit=False)
    suffix = uuid4().hex[:8]
    org1_id, org2_id = uuid4(), uuid4()
    slug1, slug2 = f"audit-org1-{suffix}", f"audit-org2-{suffix}"
    pw = "pg-audit-secret-password-123"
    bad_pw = "pg-audit-wrong-password-999"

    emp1_id = uuid4()
    emp_email = f"emp-{suffix}@org1.invalid"
    mgr_email = f"mgr-{suffix}@org1.invalid"
    admin1_email = f"admin1-{suffix}@org1.invalid"
    super1_email = f"super1-{suffix}@org1.invalid"
    admin2_email = f"admin2-{suffix}@org2.invalid"

    async with Session() as s:
        s.add_all([
            Organization(id=org1_id, name="Audit Org 1", slug=slug1, is_active=True),
            Organization(id=org2_id, name="Audit Org 2", slug=slug2, is_active=True),
        ])
        await s.flush()
        s.add_all([
            User(id=emp1_id, org_id=org1_id, email=emp_email, full_name="Emp", role="employee", is_active=True),
            User(id=uuid4(), org_id=org1_id, email=mgr_email, full_name="Mgr", role="manager", is_active=True),
            User(id=uuid4(), org_id=org1_id, email=admin1_email, full_name="Admin1", role="orgadmin", is_active=True),
            User(id=uuid4(), org_id=org1_id, email=super1_email, full_name="Super1", role="superadmin", is_active=True),
            User(id=uuid4(), org_id=org2_id, email=admin2_email, full_name="Admin2", role="orgadmin", is_active=True),
        ])
        await s.flush()
        await set_user_password(s, org_slug=slug1, email=emp_email, password=pw)
        await set_user_password(s, org_slug=slug1, email=mgr_email, password=pw)
        await set_user_password(s, org_slug=slug1, email=admin1_email, password=pw)
        await set_user_password(s, org_slug=slug1, email=super1_email, password=pw)
        await set_user_password(s, org_slug=slug2, email=admin2_email, password=pw)
        await s.commit()

    embedder = FakeEmbedder()
    retrieval = RetrievalService(embedder=embedder)

    from app.api.v1.endpoints import documents as document_routes

    async def no_bg(*args, **kwargs):
        return True

    monkeypatch.setattr(document_routes, "process_document", no_bg)
    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_ROOT", tmp_path / "storage")
    monkeypatch.setattr(settings, "AUTH_MODE", "session")
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    auth_core.login_rate_limiter.reset()

    async def override_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_retrieval_service] = lambda: retrieval
    app.dependency_overrides[get_generation_service] = lambda: _FakeGen()

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Failed login & rate limit for org1
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": emp_email, "password": bad_pw})).status_code == 401
            for _ in range(5):
                await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": f"lock-{suffix}@org1.invalid", "password": bad_pw})
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": f"lock-{suffix}@org1.invalid", "password": bad_pw})).status_code == 429

            # 2. Admin1 login + upload + complete doc + answered & abstained queries + logout
            r_login = await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": admin1_email, "password": pw})
            assert r_login.status_code == 200
            session_cookie = r_login.cookies["knexus_session"]

            r_up = await client.post(
                "/api/v1/documents/upload",
                headers={"X-KNEXUS-CSRF": "1"},
                files=[
                    ("file", ("retention.docx", _make_docx(), DOCX_MIME)),
                    ("allowed_roles", (None, "orgadmin")),
                    ("title", (None, "PG Retention Policy")),
                ],
            )
            assert r_up.status_code == 202
            doc_id = UUID(r_up.json()["document_id"])

            async with Session() as s:
                db_doc = await s.get(Document, doc_id)
                db_doc.status = "complete"
                db_doc.chunk_count = 1
                chunk_id = uuid4()
                question_text = "What is the compliance retention rule?"
                chunk_text = "CONFIDENTIAL_DOC_BODY_NEVER_AUDITED"
                vec = embedder.embed_texts([question_text])[0]
                s.add(DocumentChunk(
                    id=chunk_id, org_id=org1_id, document_id=doc_id, chunk_index=0,
                    content=chunk_text, page=1, token_count=5, source_metadata={"page": 1},
                ))
                await s.flush()
                s.add(Embedding(
                    id=uuid4(), org_id=org1_id, document_id=doc_id, chunk_id=chunk_id,
                    embedding=vec, model_name=embedder.model_name,
                    model_revision=embedder.model_revision, is_active=True,
                ))
                await s.commit()

            r_q1 = await client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": question_text, "top_k": 3},
            )
            assert r_q1.status_code == 200
            assert r_q1.json()["abstained"] is False

            # Switch to employee -> abstained query + 403 on /audit
            assert (await client.post("/api/v1/auth/logout", headers={"X-KNEXUS-CSRF": "1"})).status_code == 204
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": emp_email, "password": pw})).status_code == 200
            r_q2 = await client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": "Something employee cannot see", "top_k": 3},
            )
            assert r_q2.status_code == 200
            assert r_q2.json()["abstained"] is True
            assert (await client.get("/api/v1/audit")).status_code == 403

            # Manager -> 403 on /audit
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": mgr_email, "password": pw})).status_code == 200
            assert (await client.get("/api/v1/audit")).status_code == 403

            # Org2 admin -> creates org2 event
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug2, "email": admin2_email, "password": pw})).status_code == 200
            r_org2_audit = await client.get("/api/v1/audit")
            assert r_org2_audit.status_code == 200
            assert len(r_org2_audit.json()["items"]) == 1
            assert all(item["org_id"] == str(org2_id) for item in r_org2_audit.json()["items"])

            # Admin1 -> paginated read, org1 only, action filter
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": admin1_email, "password": pw})).status_code == 200
            all_org1 = []
            cursor = None
            while True:
                params = {"limit": 2}
                if cursor is not None:
                    params["before"] = cursor
                page = (await client.get("/api/v1/audit", params=params)).json()
                assert len(page["items"]) <= 2
                assert all(item["org_id"] == str(org1_id) for item in page["items"])
                all_org1.extend(page["items"])
                cursor = page["next_before"]
                if cursor is None:
                    break

            assert len(all_org1) >= 12
            emp_failures = [
                item for item in all_org1
                if item["action"] == "auth.login.failure" and item["actor_email"] == emp_email
            ]
            assert len(emp_failures) == 1
            assert emp_failures[0]["actor_user_id"] is None
            assert emp_failures[0]["actor_email"] == emp_email
            assert emp_failures[0]["target_type"] == "user"
            assert emp_failures[0]["target_id"] == str(emp1_id)
            assert emp_failures[0]["details"] == {"reason": "invalid_credentials"}
            assert bad_pw not in json.dumps(emp_failures[0])
            assert pw not in json.dumps(emp_failures[0])
            q_filtered = (await client.get("/api/v1/audit", params={"action": "query.ask"})).json()
            assert len(q_filtered["items"]) == 2
            assert {item["details"]["abstained"] for item in q_filtered["items"]} == {False, True}

            # Superadmin -> allowed, scoped to org1 only
            assert (await client.post("/api/v1/auth/login", json={"organization_slug": slug1, "email": super1_email, "password": pw})).status_code == 200
            r_super = await client.get("/api/v1/audit")
            assert r_super.status_code == 200
            assert all(item["org_id"] == str(org1_id) for item in r_super.json()["items"])

            dumped = json.dumps(all_org1)
            for secret in (pw, bad_pw, session_cookie, "CONFIDENTIAL_DOC_BODY_NEVER_AUDITED"):
                assert secret not in dumped
    finally:
        app.dependency_overrides.clear()
        auth_core.login_rate_limiter.reset()


@pytest.mark.asyncio
async def test_postgres_migration_0003_downgrade_and_upgrade(pg_engine, monkeypatch):
    url = _guard_audit_database_url()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(settings, "DATABASE_URL", url)

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend/alembic"))

    def _run_downgrade():
        command.downgrade(cfg, "0002_auth_sessions")

    def _run_upgrade():
        command.upgrade(cfg, "0003_audit_events")

    try:
        await asyncio.to_thread(_run_downgrade)
        async with pg_engine.connect() as conn:
            table_exists = await conn.scalar(text("SELECT to_regclass('public.audit_events')"))
            assert table_exists is None
            fn_exists = await conn.scalar(
                text("SELECT count(*) FROM pg_proc WHERE proname = 'prevent_audit_events_mutation'")
            )
            assert fn_exists == 0
    finally:
        await asyncio.to_thread(_run_upgrade)

    async with pg_engine.connect() as conn:
        table_exists = await conn.scalar(text("SELECT to_regclass('public.audit_events')"))
        assert table_exists == "audit_events"
        trig_count = await conn.scalar(
            text(
                "SELECT count(*) FROM pg_trigger "
                "WHERE tgrelid = 'public.audit_events'::regclass AND NOT tgisinternal"
            )
        )
        assert trig_count == 2
