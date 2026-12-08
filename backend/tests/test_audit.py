"""Offline unit, contract, and route tests for Phase 2 append-only audit logging."""
from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID, uuid4

from docx import Document as WordDocument
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.api.dependencies import get_current_actor, get_generation_service, get_retrieval_service
from app.core import auth as auth_core
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models import (
    AUDIT_ACTION_VALUES,
    AuditEvent,
    AuthSession,
    Document,
    DocumentChunk,
    Embedding,
    IngestionJob,
    Organization,
    User,
)
from app.schemas import ActorContext, EvidenceChunk, GenerationResult
from app.services import audit
from app.services.ingestion.embedding import FakeEmbedder
from app.services.retrieval.service import RetrievalService

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _make_docx(text: str = "Audit policy retention is seven years.") -> bytes:
    doc = WordDocument()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


class _Result:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


class InMemoryAuditSession:
    """In-memory AsyncSession double supporting auth, uploads, retrieval, and audit reads."""

    def __init__(self):
        self.orgs: dict[UUID, Organization] = {}
        self.users: dict[UUID, User] = {}
        self.sessions: dict[UUID, AuthSession] = {}
        self.documents: dict[UUID, Document] = {}
        self.jobs: dict[UUID, IngestionJob] = {}
        self.chunks: dict[UUID, DocumentChunk] = {}
        self.embeddings: list[Embedding] = []
        self.audit_events: list[AuditEvent] = []
        self.commits = 0
        self.rollbacks = 0

    def add(self, row):
        if getattr(row, "id", None) is None:
            row.id = uuid4()
        if isinstance(row, Organization):
            self.orgs[row.id] = row
        elif isinstance(row, User):
            self.users[row.id] = row
        elif isinstance(row, AuthSession):
            self.sessions[row.id] = row
        elif isinstance(row, Document):
            self.documents[row.id] = row
        elif isinstance(row, IngestionJob):
            self.jobs[row.id] = row
        elif isinstance(row, DocumentChunk):
            self.chunks[row.id] = row
        elif isinstance(row, Embedding):
            self.embeddings.append(row)
        elif isinstance(row, AuditEvent):
            if row.created_at is None:
                row.created_at = datetime.now(timezone.utc)
            self.audit_events.append(row)

    async def flush(self):
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def get(self, model, key):
        if model is Organization:
            return self.orgs.get(key)
        if model is User:
            return self.users.get(key)
        if model is Document:
            return self.documents.get(key)
        return None

    async def execute(self, statement):
        sql = str(statement)
        compiled = statement.compile(dialect=postgresql.dialect())
        params = compiled.params

        if sql.startswith("UPDATE auth_sessions"):
            token_hash = next((v for k, v in params.items() if "token_hash" in k), None)
            revoked_at = next((v for k, v in params.items() if "revoked_at" in k), None)
            for sess in self.sessions.values():
                if sess.token_hash == token_hash and sess.revoked_at is None:
                    sess.revoked_at = revoked_at
            return _Result()

        if "FROM auth_sessions" in sql:
            token_hash = next((v for k, v in params.items() if "token_hash" in k), None)
            for sess in self.sessions.values():
                if sess.token_hash == token_hash:
                    user = self.users.get(sess.user_id)
                    org = self.orgs.get(sess.org_id)
                    if user is not None and org is not None:
                        return _Result([(sess, user, org)])
            return _Result()

        if "FROM organizations" in sql and "FROM users" not in sql:
            slug = next((v for k, v in params.items() if "slug" in k), None)
            return _Result([o for o in self.orgs.values() if o.slug == slug])

        if "FROM users" in sql:
            org_id = next((v for k, v in params.items() if "org_id" in k), None)
            email = next((v for k, v in params.items() if "lower" in k or "email" in k), None)
            matches = [
                u
                for u in self.users.values()
                if (org_id is None or u.org_id == org_id)
                and (email is None or u.email.lower() == str(email).lower())
            ]
            return _Result(matches)

        if "FROM audit_events" in sql:
            org_id = next((v for k, v in params.items() if "org_id" in k), None)
            before = next((v for k, v in params.items() if "created_at" in k), None)
            action = next((v for k, v in params.items() if "action" in k), None)
            limit = next((v for k, v in params.items() if "param_" in k), None)

            rows = [
                ev
                for ev in self.audit_events
                if (org_id is None or ev.org_id == org_id)
                and (before is None or ev.created_at < before)
                and (action is None or ev.action == action)
            ]
            rows.sort(key=lambda ev: (ev.created_at, ev.id), reverse=True)
            if isinstance(limit, int):
                rows = rows[:limit]
            return _Result(rows)

        return _Result()


class _StaticRetrieval:
    def __init__(self, evidence):
        self.evidence = evidence

    async def retrieve(self, session, actor, question, top_k):
        return list(self.evidence)


class _FakeGen:
    provider = "fake"
    model = "fake"

    def __init__(self, abstain: bool = False):
        self._abstain = abstain

    async def generate(self, request):
        if self._abstain or not request.evidence:
            return GenerationResult(
                answer=None,
                cited_ids=[],
                abstained=True,
                abstention_reason="Insufficient evidence.",
            )
        return GenerationResult(
            answer=f"Policy from {request.evidence[0].document_title} [1].",
            cited_ids=[request.evidence[0].citation_id],
            abstained=False,
            abstention_reason=None,
        )


def test_audit_model_migration_and_triggers_parity():
    table = AuditEvent.__table__
    assert table.name == "audit_events"
    assert set(table.c.keys()) == {
        "id",
        "org_id",
        "actor_user_id",
        "actor_email",
        "action",
        "target_type",
        "target_id",
        "ip",
        "details",
        "created_at",
    }
    assert table.c.org_id.nullable is False
    assert table.c.actor_user_id.nullable is True
    assert table.c.created_at.type.timezone is True

    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "CREATE TABLE audit_events" in ddl

    idx = next(i for i in table.indexes if i.name == "ix_audit_events_org_created_at")
    idx_sql = str(CreateIndex(idx).compile(dialect=postgresql.dialect()))
    assert "org_id, created_at DESC" in idx_sql

    checks = {
        c.name: str(c.sqltext)
        for c in table.constraints
        if isinstance(c, CheckConstraint)
    }
    assert "ck_audit_events_action" in checks
    for action in AUDIT_ACTION_VALUES:
        assert action in checks["ck_audit_events_action"]

    fks = {
        c.name: [el.target_fullname for el in c.elements]
        for c in table.constraints
        if isinstance(c, ForeignKeyConstraint)
    }
    assert fks["fk_audit_events_org_id"] == ["organizations.id"]
    assert fks["fk_audit_events_actor_user_id"] == ["users.id"]

    mig_path = REPO_ROOT / "backend/alembic/versions/0003_audit_events.py"
    mig_src = mig_path.read_text(encoding="utf-8")
    ast.parse(mig_src)
    assert 'revision: str = "0003_audit_events"' in mig_src
    assert 'down_revision: Union[str, None] = "0002_auth_sessions"' in mig_src
    assert "BEFORE UPDATE OR DELETE ON audit_events" in mig_src
    assert "BEFORE TRUNCATE ON audit_events" in mig_src
    assert "DROP TRIGGER IF EXISTS trg_audit_events_no_truncate ON audit_events" in mig_src
    assert "DROP TRIGGER IF EXISTS trg_audit_events_no_update_delete ON audit_events" in mig_src
    assert 'op.drop_table("audit_events")' in mig_src


def test_openapi_contract_file_is_fresh_and_exposes_audit():
    contract_path = REPO_ROOT / "contracts/openapi.json"
    assert contract_path.is_file()
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert contract == app.openapi()
    audit_path = contract["paths"]["/api/v1/audit"]
    assert set(audit_path.keys()) == {"get"}
    param_names = {p["name"] for p in audit_path["get"]["parameters"]}
    assert param_names == {"limit", "before", "action"}


@pytest.mark.asyncio
async def test_audit_service_sanitizes_secrets_and_never_commits():
    db = InMemoryAuditSession()
    org_id = uuid4()
    doc_id = uuid4()
    actor = ActorContext(user_id=uuid4(), org_id=org_id, effective_roles=["orgadmin"])
    db.add(
        User(
            id=actor.user_id,
            org_id=org_id,
            email="admin@acme.invalid",
            full_name="Admin",
            role="orgadmin",
            is_active=True,
        )
    )

    event = await audit.record(
        db,
        org_id=org_id,
        actor=actor,
        action="query.ask",
        target_type="document",
        target_id=doc_id,
        ip="127.0.0.1",
        details={
            "question": "What is policy?",
            "cited_document_ids": [doc_id],
            "password": "leaked-password",
            "token": "raw-session-token",
            "cookie": "knexus_session=xyz",
            "X-KNEXUS-CSRF": "1",
            "chunk_text": "SECRET CHUNK TEXT",
            "excerpt": "SECRET EXCERPT",
        },
    )

    assert db.commits == 0
    assert len(db.audit_events) == 1
    assert event.actor_email == "admin@acme.invalid"
    assert event.details == {"question": "What is policy?", "cited_document_ids": [str(doc_id)]}

    with pytest.raises(ValueError, match="Unsupported audit action"):
        await audit.record(db, org_id=org_id, actor=actor, action="audit.delete")


def _setup_audit_env(monkeypatch):
    auth_core.login_rate_limiter.reset()
    db = InMemoryAuditSession()

    org1_id, org2_id = uuid4(), uuid4()
    org1 = Organization(id=org1_id, name="Org One", slug="org-one", is_active=True)
    org2 = Organization(id=org2_id, name="Org Two", slug="org-two", is_active=True)

    pw = "very-strong-audit-password-123"
    pw_hash = auth_core.hash_password(pw)

    emp1 = User(
        id=uuid4(), org_id=org1_id, email="emp1@org1.invalid",
        full_name="Emp 1", role="employee", is_active=True, password_hash=pw_hash,
    )
    mgr1 = User(
        id=uuid4(), org_id=org1_id, email="mgr1@org1.invalid",
        full_name="Mgr 1", role="manager", is_active=True, password_hash=pw_hash,
    )
    admin1 = User(
        id=uuid4(), org_id=org1_id, email="admin1@org1.invalid",
        full_name="Admin 1", role="orgadmin", is_active=True, password_hash=pw_hash,
    )
    super1 = User(
        id=uuid4(), org_id=org1_id, email="super1@org1.invalid",
        full_name="Super 1", role="superadmin", is_active=True, password_hash=pw_hash,
    )
    admin2 = User(
        id=uuid4(), org_id=org2_id, email="admin2@org2.invalid",
        full_name="Admin 2", role="orgadmin", is_active=True, password_hash=pw_hash,
    )

    for row in (org1, org2, emp1, mgr1, admin1, super1, admin2):
        db.add(row)

    monkeypatch.setattr(settings, "AUTH_MODE", "session")
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    return db, org1, org2, emp1, mgr1, admin1, super1, admin2, pw


def test_auth_upload_and_query_events_recorded_without_secrets(monkeypatch, tmp_path):
    db, org1, _org2, emp1, _mgr1, admin1, _super1, _admin2, pw = _setup_audit_env(monkeypatch)
    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_ROOT", tmp_path / "storage")

    doc_id = uuid4()
    evidence = [
        EvidenceChunk(
            citation_id=1,
            chunk_id=uuid4(),
            document_id=doc_id,
            document_title="Security Policy",
            chunk_index=0,
            page=1,
            content="CONFIDENTIAL_CHUNK_TEXT_MUST_NOT_APPEAR_IN_AUDIT",
            similarity_score=0.91,
        )
    ]

    from app.api.v1.endpoints import documents as document_routes

    async def no_bg(*args, **kwargs):
        return True

    monkeypatch.setattr(document_routes, "process_document", no_bg)

    gen_holder = {"svc": _FakeGen(abstain=False)}
    retrieval_holder = {"svc": _StaticRetrieval(evidence)}

    async def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_retrieval_service] = lambda: retrieval_holder["svc"]
    app.dependency_overrides[get_generation_service] = lambda: gen_holder["svc"]

    try:
        with TestClient(app) as client:
            # 1. Failed login (wrong password)
            bad_pw = "wrong-secret-password-999"
            r_fail = client.post(
                "/api/v1/auth/login",
                json={"organization_slug": org1.slug, "email": emp1.email, "password": bad_pw},
            )
            assert r_fail.status_code == 401

            # 2. Successful login
            r_ok = client.post(
                "/api/v1/auth/login",
                json={"organization_slug": org1.slug, "email": admin1.email, "password": pw},
            )
            assert r_ok.status_code == 200
            session_cookie = r_ok.cookies["knexus_session"]

            # 3. Document upload
            r_up = client.post(
                "/api/v1/documents/upload",
                headers={"X-KNEXUS-CSRF": "1"},
                files=[
                    ("file", ("policy.docx", _make_docx(), DOCX_MIME)),
                    ("allowed_roles", (None, "employee")),
                    ("title", (None, "Security Handbook")),
                ],
            )
            assert r_up.status_code == 202
            uploaded_doc_id = r_up.json()["document_id"]

            # 4. Query answered
            r_q1 = client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": "What is the retention rule?", "top_k": 3},
            )
            assert r_q1.status_code == 200
            assert r_q1.json()["abstained"] is False

            # 5. Query abstained (empty evidence)
            retrieval_holder["svc"] = _StaticRetrieval([])
            r_q2 = client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": "Unknown topic?", "top_k": 5},
            )
            assert r_q2.status_code == 200
            assert r_q2.json()["abstained"] is True

            # 6. Query abstained (generator abstention)
            retrieval_holder["svc"] = _StaticRetrieval(evidence)
            gen_holder["svc"] = _FakeGen(abstain=True)
            r_q3 = client.post(
                "/api/v1/query",
                headers={"X-KNEXUS-CSRF": "1"},
                json={"question": "Unanswerable?", "top_k": 4},
            )
            assert r_q3.status_code == 200
            assert r_q3.json()["abstained"] is True

            # 7. Logout
            r_out = client.post("/api/v1/auth/logout", headers={"X-KNEXUS-CSRF": "1"})
            assert r_out.status_code == 204

            # 8. Rate-limited login failure
            for _ in range(5):
                r_attempt = client.post(
                    "/api/v1/auth/login",
                    json={"organization_slug": org1.slug, "email": "brute@org1.invalid", "password": bad_pw},
                )
                assert r_attempt.status_code == 401
            r_limited = client.post(
                "/api/v1/auth/login",
                json={"organization_slug": org1.slug, "email": "brute@org1.invalid", "password": bad_pw},
            )
            assert r_limited.status_code == 429

            # 9. Unknown org slug failure returns 401 cleanly
            r_unknown_org = client.post(
                "/api/v1/auth/login",
                json={"organization_slug": "missing-org", "email": emp1.email, "password": bad_pw},
            )
            assert r_unknown_org.status_code == 401

        actions = [e.action for e in db.audit_events]
        assert "auth.login.failure" in actions
        assert "auth.login.success" in actions
        assert "document.upload" in actions
        assert actions.count("query.ask") == 3
        assert "auth.logout" in actions

        wrong_pw_events = [
            e for e in db.audit_events
            if e.action == "auth.login.failure" and e.actor_email == emp1.email
        ]
        assert len(wrong_pw_events) == 1
        assert wrong_pw_events[0].actor_user_id is None
        assert wrong_pw_events[0].actor_email == emp1.email
        assert wrong_pw_events[0].target_type == "user"
        assert wrong_pw_events[0].target_id == emp1.id
        assert wrong_pw_events[0].details == {"reason": "invalid_credentials"}
        assert bad_pw not in json.dumps(wrong_pw_events[0].details)

        rate_limited_events = [
            e for e in db.audit_events
            if e.action == "auth.login.failure" and e.details.get("reason") == "rate_limited"
        ]
        assert len(rate_limited_events) == 1
        assert rate_limited_events[0].actor_user_id is None
        assert rate_limited_events[0].actor_email == "brute@org1.invalid"
        assert rate_limited_events[0].org_id == org1.id

        upload_ev = next(e for e in db.audit_events if e.action == "document.upload")
        assert str(upload_ev.target_id) == uploaded_doc_id
        assert upload_ev.details["title"] == "Security Handbook"
        assert upload_ev.details["allowed_roles"] == ["employee"]
        assert upload_ev.details["mime_type"] == DOCX_MIME
        assert upload_ev.details["size_bytes"] > 0

        query_evs = [e for e in db.audit_events if e.action == "query.ask"]
        assert query_evs[0].details["abstained"] is False
        assert query_evs[0].details["cited_document_ids"] == [str(doc_id)]
        assert query_evs[0].details["top_k"] == 3
        assert query_evs[0].details["retrieval_ms"] >= 0
        assert query_evs[0].details["generation_ms"] >= 0
        assert query_evs[1].details["abstained"] is True
        assert query_evs[1].details["cited_document_ids"] == []
        assert query_evs[2].details["abstained"] is True

        serialized_all = json.dumps(
            [
                {
                    "actor_email": e.actor_email,
                    "action": e.action,
                    "target_type": e.target_type,
                    "details": e.details,
                }
                for e in db.audit_events
            ]
        )
        for forbidden in (pw, bad_pw, session_cookie, "CONFIDENTIAL_CHUNK_TEXT_MUST_NOT_APPEAR_IN_AUDIT", admin1.password_hash):
            assert forbidden not in serialized_all
    finally:
        app.dependency_overrides.clear()
        auth_core.login_rate_limiter.reset()


def test_audit_endpoint_rbac_org_isolation_pagination_filter_and_readonly(monkeypatch):
    db, org1, org2, emp1, mgr1, admin1, super1, admin2, pw = _setup_audit_env(monkeypatch)
    base_time = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)

    org1_events = [
        AuditEvent(
            id=uuid4(), org_id=org1.id, actor_user_id=emp1.id, actor_email=emp1.email,
            action="auth.login.success", ip="10.0.0.1", details={},
            created_at=base_time + timedelta(seconds=1),
        ),
        AuditEvent(
            id=uuid4(), org_id=org1.id, actor_user_id=emp1.id, actor_email=emp1.email,
            action="query.ask", ip="10.0.0.1", details={"question": "q1", "top_k": 5, "abstained": False, "cited_document_ids": [], "retrieval_ms": 1.0, "generation_ms": 2.0},
            created_at=base_time + timedelta(seconds=2),
        ),
        AuditEvent(
            id=uuid4(), org_id=org1.id, actor_user_id=mgr1.id, actor_email=mgr1.email,
            action="document.upload", ip="10.0.0.2", details={"title": "Doc"},
            created_at=base_time + timedelta(seconds=3),
        ),
        AuditEvent(
            id=uuid4(), org_id=org1.id, actor_user_id=emp1.id, actor_email=emp1.email,
            action="query.ask", ip="10.0.0.1", details={"question": "q2", "top_k": 5, "abstained": True, "cited_document_ids": [], "retrieval_ms": 1.0, "generation_ms": 0.0},
            created_at=base_time + timedelta(seconds=4),
        ),
        AuditEvent(
            id=uuid4(), org_id=org1.id, actor_user_id=emp1.id, actor_email=emp1.email,
            action="auth.logout", ip="10.0.0.1", details={},
            created_at=base_time + timedelta(seconds=5),
        ),
    ]
    org2_event = AuditEvent(
        id=uuid4(), org_id=org2.id, actor_user_id=admin2.id, actor_email=admin2.email,
        action="query.ask", ip="10.0.2.1", details={"question": "secret org2"},
        created_at=base_time + timedelta(seconds=10),
    )
    for ev in [*org1_events, org2_event]:
        db.add(ev)

    async def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401
            assert client.get("/api/v1/audit").status_code == 401

            # Employee -> 403
            client.post("/api/v1/auth/login", json={"organization_slug": org1.slug, "email": emp1.email, "password": pw})
            assert client.get("/api/v1/audit").status_code == 403

            # Manager -> 403
            client.post("/api/v1/auth/login", json={"organization_slug": org1.slug, "email": mgr1.email, "password": pw})
            assert client.get("/api/v1/audit").status_code == 403

            # Orgadmin -> 200, own org only, cursor pagination
            client.post("/api/v1/auth/login", json={"organization_slug": org1.slug, "email": admin1.email, "password": pw})
            # Note: login added one auth.login.success event for admin1 as newest, plus the 3 earlier logins!
            # Filter by action=query.ask to test exact count=2 without login noise, and also test full pagination.
            p1 = client.get("/api/v1/audit", params={"limit": 2})
            assert p1.status_code == 200
            body1 = p1.json()
            assert len(body1["items"]) == 2
            assert body1["next_before"] is not None

            seen_ids = []
            cursor = None
            while True:
                params = {"limit": 2}
                if cursor is not None:
                    params["before"] = cursor
                page = client.get("/api/v1/audit", params=params).json()
                assert all(item["org_id"] == str(org1.id) for item in page["items"])
                seen_ids.extend(item["id"] for item in page["items"])
                cursor = page["next_before"]
                if cursor is None:
                    break
            assert str(org2_event.id) not in seen_ids
            assert all(str(e.id) in seen_ids for e in org1_events)

            # Action filter
            filtered = client.get("/api/v1/audit", params={"action": "query.ask"})
            assert filtered.status_code == 200
            f_items = filtered.json()["items"]
            assert [item["details"]["question"] for item in f_items] == ["q2", "q1"]
            assert filtered.json()["next_before"] is None

            # Validation guards
            assert client.get("/api/v1/audit", params={"limit": 0}).status_code == 422
            assert client.get("/api/v1/audit", params={"limit": 101}).status_code == 422
            assert client.get("/api/v1/audit", params={"action": "not.valid"}).status_code == 422
            assert client.get("/api/v1/audit", params={"org_id": str(org2.id)}).status_code == 422

            # Superadmin -> 200, still scoped to own org
            client.post("/api/v1/auth/login", json={"organization_slug": org1.slug, "email": super1.email, "password": pw})
            s_resp = client.get("/api/v1/audit", params={"action": "query.ask"})
            assert s_resp.status_code == 200
            assert all(item["org_id"] == str(org1.id) for item in s_resp.json()["items"])

            # Read-only: no mutation routes exist
            for method in ("post", "put", "patch", "delete"):
                r_mut = getattr(client, method)("/api/v1/audit", headers={"X-KNEXUS-CSRF": "1"})
                assert r_mut.status_code == 405
            assert client.delete(f"/api/v1/audit/{org1_events[0].id}", headers={"X-KNEXUS-CSRF": "1"}).status_code == 404
    finally:
        app.dependency_overrides.clear()
        auth_core.login_rate_limiter.reset()
