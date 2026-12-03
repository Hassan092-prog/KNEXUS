"""Disposable PostgreSQL integration tests for Phase 2 server-side session auth."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_generation_service, get_retrieval_service
from app.core import auth as auth_core
from app.core.config import settings
from app.core.database import get_db
from app.db.set_password import set_user_password
from app.main import app
from app.models import AuthSession, Document, DocumentChunk, Embedding, Organization, User
from app.schemas import GenerationResult
from app.services.ingestion.embedding import FakeEmbedder
from app.services.retrieval.service import RetrievalService
from tests.postgres_guard import guard_disposable_database_url
from tests.test_persistence_postgres import _assert_pg_constraint


@pytest_asyncio.fixture
async def pg_engine():
    if os.environ.get("KNEXUS_ENABLE_DISPOSABLE_PG_TESTS") not in ("1", "true", "TRUE", "yes", "YES"):
        pytest.skip("Disposable PostgreSQL test skipped; set KNEXUS_ENABLE_DISPOSABLE_PG_TESTS=1 to run against an isolated target")
    url = guard_disposable_database_url()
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
            return GenerationResult(answer=None, cited_ids=[], abstained=True, abstention_reason="No evidence")
        return GenerationResult(
            answer=f"Cited from {request.evidence[0].document_title} [1].",
            cited_ids=[request.evidence[0].citation_id],
            abstained=False,
            abstention_reason=None,
        )


@pytest.mark.asyncio
async def test_postgres_auth_session_constraints_and_composite_fk(pg_engine):
    Session = async_sessionmaker(pg_engine, expire_on_commit=False)
    suffix = uuid4().hex[:8]
    org1_id, org2_id, user1_id = uuid4(), uuid4(), uuid4()

    async with Session() as s:
        s.add_all([
            Organization(id=org1_id, name="Org One", slug=f"org-one-{suffix}"),
            Organization(id=org2_id, name="Org Two", slug=f"org-two-{suffix}"),
        ])
        await s.flush()
        s.add(
            User(
                id=user1_id,
                org_id=org1_id,
                email=f"u1-{suffix}@example.invalid",
                full_name="User One",
                role="employee",
                is_active=True,
            )
        )
        await s.commit()

    async with Session() as s:
        s.add(
            AuthSession(
                org_id=org2_id,
                user_id=user1_id,
                token_hash="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            await s.commit()
        _assert_pg_constraint(exc_info.value, "23503", "fk_auth_sessions_user_same_org")

    async with Session() as s:
        s.add(
            AuthSession(
                org_id=org1_id,
                user_id=user1_id,
                token_hash="short",
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
            )
        )
        with pytest.raises(IntegrityError) as exc_info:
            await s.commit()
        _assert_pg_constraint(exc_info.value, "23514", "ck_auth_sessions_token_hash_len")


@pytest.mark.asyncio
async def test_postgres_end_to_end_session_auth_retrieval_role_change_and_deactivation(
    pg_engine, monkeypatch
):
    Session = async_sessionmaker(pg_engine, expire_on_commit=False)
    suffix = uuid4().hex[:8]
    org_id, emp_id, mgr_id = uuid4(), uuid4(), uuid4()
    slug = f"acme-{suffix}"
    emp_email = f"emp-{suffix}@acme.invalid"
    mgr_email = f"mgr-{suffix}@acme.invalid"

    embedder = FakeEmbedder()
    vec = embedder.embed_texts(["annual leave and bonus policy"])[0]

    async with Session() as s:
        org = Organization(id=org_id, name="Acme PG", slug=slug, is_active=True)
        emp = User(
            id=emp_id, org_id=org_id, email=emp_email,
            full_name="PG Employee", role="employee", is_active=True,
        )
        mgr = User(
            id=mgr_id, org_id=org_id, email=mgr_email,
            full_name="PG Manager", role="manager", is_active=True,
        )
        s.add_all([org, emp, mgr])
        await s.flush()
        await set_user_password(s, org_slug=slug, email=emp_email, password="pg-secret-password-123")
        await set_user_password(s, org_slug=slug, email=mgr_email, password="pg-mgr-password-123")

        doc_emp = Document(
            id=uuid4(), org_id=org_id, uploaded_by=mgr_id,
            title="PG Employee Doc", source_type="docx", original_filename="e.docx",
            storage_key="e.docx", file_size_bytes=64, allowed_roles=["employee"],
            status="complete", chunk_count=1, metadata_json={}, is_deleted=False,
        )
        doc_mgr = Document(
            id=uuid4(), org_id=org_id, uploaded_by=mgr_id,
            title="PG Manager Secret", source_type="docx", original_filename="m.docx",
            storage_key="m.docx", file_size_bytes=64, allowed_roles=["manager"],
            status="complete", chunk_count=1, metadata_json={}, is_deleted=False,
        )
        chunk_emp = DocumentChunk(
            id=uuid4(), org_id=org_id, document_id=doc_emp.id, chunk_index=0,
            content="Employee annual leave policy.", token_count=6,
        )
        chunk_mgr = DocumentChunk(
            id=uuid4(), org_id=org_id, document_id=doc_mgr.id, chunk_index=0,
            content="Manager executive bonus pool.", token_count=6,
        )
        emb_emp = Embedding(
            id=uuid4(), org_id=org_id, document_id=doc_emp.id, chunk_id=chunk_emp.id,
            model_name=embedder.model_name, model_revision=embedder.model_revision,
            embedding=vec, is_active=True,
        )
        emb_mgr = Embedding(
            id=uuid4(), org_id=org_id, document_id=doc_mgr.id, chunk_id=chunk_mgr.id,
            model_name=embedder.model_name, model_revision=embedder.model_revision,
            embedding=vec, is_active=True,
        )
        s.add_all([doc_emp, doc_mgr, chunk_emp, chunk_mgr, emb_emp, emb_mgr])
        await s.commit()

    monkeypatch.setattr(settings, "AUTH_MODE", "session")
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    auth_core.login_rate_limiter.reset()

    async def override_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_retrieval_service] = lambda: RetrievalService(
        embedder, minimum_similarity=0.35
    )
    app.dependency_overrides[get_generation_service] = lambda: _FakeGen()
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="https://testserver") as client:
            r_login = await client.post(
                "/api/v1/auth/login",
                json={"organization_slug": slug, "email": emp_email, "password": "pg-secret-password-123"},
            )
            assert r_login.status_code == 200
            token = client.cookies.get("knexus_session")
            assert token

            r_list = await client.get("/api/v1/documents")
            assert r_list.status_code == 200
            assert [d["id"] for d in r_list.json()["data"]] == [str(doc_emp.id)]
            assert (await client.get(f"/api/v1/documents/{doc_mgr.id}")).status_code == 403

            r_q = await client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": "annual leave and bonus policy", "top_k": 5},
            )
            assert r_q.status_code == 200
            assert {c["document_id"] for c in r_q.json()["citations"]} == {str(doc_emp.id)}

            async with Session() as s:
                db_emp = await s.get(User, emp_id)
                db_emp.role = "manager"
                await s.commit()

            r_me = await client.get("/api/v1/auth/me")
            assert r_me.status_code == 200
            assert r_me.json()["effective_roles"] == ["manager", "employee"]
            assert (await client.get(f"/api/v1/documents/{doc_mgr.id}")).status_code == 200

            async with Session() as s:
                db_emp = await s.get(User, emp_id)
                db_emp.is_active = False
                await s.commit()
            assert (await client.get("/api/v1/auth/me")).status_code == 401

            async with Session() as s:
                db_emp = await s.get(User, emp_id)
                db_emp.is_active = True
                db_org = await s.get(Organization, org_id)
                db_org.is_active = False
                await s.commit()
            assert (await client.get("/api/v1/auth/me")).status_code == 401

            async with Session() as s:
                db_org = await s.get(Organization, org_id)
                db_org.is_active = True
                await s.commit()
            assert (await client.get("/api/v1/auth/me")).status_code == 200
            r_out = await client.post("/api/v1/auth/logout", headers={"X-KNEXUS-CSRF": "1"})
            assert r_out.status_code == 204
            client.cookies.set("knexus_session", token)
            assert (await client.get("/api/v1/auth/me")).status_code == 401
    finally:
        app.dependency_overrides.clear()
        auth_core.login_rate_limiter.reset()
