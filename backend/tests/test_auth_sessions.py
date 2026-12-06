"""Offline unit and route tests for server-side session auth, CSRF, rate limits, and CLI."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import getpass
import hashlib
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy.dialects import postgresql

from app.api.dependencies import get_generation_service, get_retrieval_service
from app.core import auth as auth_core
from app.core.config import Settings, settings
from app.core.database import get_db
from app.db.set_password import main as set_password_main, set_user_password
from app.main import app
from app.models import AuthSession, Document, DocumentChunk, Embedding, Organization, User
from app.schemas import GenerationResult
from app.services.ingestion.embedding import FakeEmbedder
from app.services.retrieval.service import RetrievalService


class _Result:
    def __init__(self, rows=(), scalar_val=None):
        self._rows = list(rows)
        self._scalar = scalar_val

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar


class InMemoryAuthSession:
    """In-memory AsyncSession double supporting auth, document list, and retrieval queries."""

    def __init__(self):
        self.orgs: dict[UUID, Organization] = {}
        self.users: dict[UUID, User] = {}
        self.sessions: dict[UUID, AuthSession] = {}
        self.documents: dict[UUID, Document] = {}
        self.chunks: dict[UUID, DocumentChunk] = {}
        self.embeddings: list[Embedding] = []
        self.commits = 0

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
        elif isinstance(row, DocumentChunk):
            self.chunks[row.id] = row
        elif isinstance(row, Embedding):
            self.embeddings.append(row)

    async def flush(self):
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None

    async def get(self, model, key):
        if model is Document:
            return self.documents.get(key)
        if model is User:
            return self.users.get(key)
        if model is Organization:
            return self.orgs.get(key)
        return None

    @staticmethod
    def _extract_roles(params: dict) -> set[str] | None:
        roles = {
            v
            for k, v in params.items()
            if k.startswith("param_") and v in {"employee", "manager", "orgadmin", "superadmin"}
        }
        return roles or None

    def _filtered_docs(self, params: dict) -> list[Document]:
        org_id = next((v for k, v in params.items() if "org_id" in k), None)
        roles_param = self._extract_roles(params)
        docs = []
        for doc in self.documents.values():
            if org_id is not None and doc.org_id != org_id:
                continue
            if doc.is_deleted:
                continue
            if roles_param is not None and not set(doc.allowed_roles).intersection(roles_param):
                continue
            docs.append(doc)
        return docs

    async def scalar(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        return len(self._filtered_docs(compiled.params))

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
            matches = [o for o in self.orgs.values() if o.slug == slug]
            return _Result(matches)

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

        if "FROM embeddings" in sql:
            org_id = next((v for k, v in params.items() if "org_id" in k), None)
            roles_param = self._extract_roles(params)
            matches = []
            for emb in self.embeddings:
                chunk = self.chunks.get(emb.chunk_id)
                doc = self.documents.get(emb.document_id)
                if chunk is None or doc is None:
                    continue
                if org_id is not None and (emb.org_id != org_id or doc.org_id != org_id):
                    continue
                if doc.is_deleted or doc.status != "complete" or not emb.is_active:
                    continue
                if roles_param is not None and not set(doc.allowed_roles).intersection(roles_param):
                    continue
                matches.append((emb, chunk, doc, 0.92))
            return _Result(matches)

        if "FROM documents" in sql:
            return _Result(self._filtered_docs(params))

        return _Result()


class _FakeGen:
    provider = "fake"
    model = "fake"

    async def generate(self, request):
        if not request.evidence:
            return GenerationResult(answer=None, cited_ids=[], abstained=True, abstention_reason="No evidence")
        return GenerationResult(
            answer=f"Answer from {request.evidence[0].document_title} [1].",
            cited_ids=[request.evidence[0].citation_id],
            abstained=False,
            abstention_reason=None,
        )


@pytest.fixture
def auth_env(monkeypatch):
    auth_core.login_rate_limiter.reset()
    db = InMemoryAuthSession()

    org_id = uuid4()
    org = Organization(id=org_id, name="Acme Corp", slug="acme", is_active=True)
    emp_id = uuid4()
    mgr_id = uuid4()
    no_pw_id = uuid4()

    emp = User(
        id=emp_id,
        org_id=org_id,
        email="employee@acme.invalid",
        full_name="Alice Employee",
        role="employee",
        is_active=True,
        is_demo=False,
        password_hash=auth_core.hash_password("correct-horse-battery-staple"),
    )
    mgr = User(
        id=mgr_id,
        org_id=org_id,
        email="manager@acme.invalid",
        full_name="Bob Manager",
        role="manager",
        is_active=True,
        is_demo=False,
        password_hash=auth_core.hash_password("manager-very-long-password"),
    )
    no_pw = User(
        id=no_pw_id,
        org_id=org_id,
        email="nopass@acme.invalid",
        full_name="No Password",
        role="employee",
        is_active=True,
        is_demo=False,
        password_hash=None,
    )
    db.add(org)
    db.add(emp)
    db.add(mgr)
    db.add(no_pw)

    doc_emp = Document(
        id=uuid4(),
        org_id=org_id,
        uploaded_by=mgr_id,
        title="Employee Policy",
        source_type="docx",
        original_filename="emp.docx",
        storage_key="emp.docx",
        file_size_bytes=128,
        allowed_roles=["employee"],
        status="complete",
        chunk_count=1,
        metadata_json={},
        is_deleted=False,
        created_at=datetime.now(timezone.utc),
    )
    doc_mgr = Document(
        id=uuid4(),
        org_id=org_id,
        uploaded_by=mgr_id,
        title="Manager Compensation",
        source_type="docx",
        original_filename="mgr.docx",
        storage_key="mgr.docx",
        file_size_bytes=128,
        allowed_roles=["manager"],
        status="complete",
        chunk_count=1,
        metadata_json={},
        is_deleted=False,
        created_at=datetime.now(timezone.utc),
    )
    chunk_emp = DocumentChunk(
        id=uuid4(),
        org_id=org_id,
        document_id=doc_emp.id,
        chunk_index=0,
        content="Employees get 20 days of leave.",
        token_count=8,
    )
    chunk_mgr = DocumentChunk(
        id=uuid4(),
        org_id=org_id,
        document_id=doc_mgr.id,
        chunk_index=0,
        content="Executive compensation bonus schedule.",
        token_count=8,
    )
    emb_emp = Embedding(
        id=uuid4(),
        org_id=org_id,
        document_id=doc_emp.id,
        chunk_id=chunk_emp.id,
        model_name=FakeEmbedder().model_name,
        model_revision=FakeEmbedder().model_revision,
        embedding=[0.1] * 384,
        is_active=True,
    )
    emb_mgr = Embedding(
        id=uuid4(),
        org_id=org_id,
        document_id=doc_mgr.id,
        chunk_id=chunk_mgr.id,
        model_name=FakeEmbedder().model_name,
        model_revision=FakeEmbedder().model_revision,
        embedding=[0.1] * 384,
        is_active=True,
    )
    for row in (doc_emp, doc_mgr, chunk_emp, chunk_mgr, emb_emp, emb_mgr):
        db.add(row)

    monkeypatch.setattr(settings, "AUTH_MODE", "session")
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    monkeypatch.setattr(settings, "SESSION_TTL_MINUTES", 480)

    async def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_retrieval_service] = lambda: RetrievalService(
        FakeEmbedder(), minimum_similarity=0.35
    )
    app.dependency_overrides[get_generation_service] = lambda: _FakeGen()
    try:
        with TestClient(app, base_url="https://testserver") as client:
            yield {
                "client": client,
                "db": db,
                "org": org,
                "emp": emp,
                "mgr": mgr,
                "no_pw": no_pw,
                "doc_emp": doc_emp,
                "doc_mgr": doc_mgr,
            }
    finally:
        app.dependency_overrides.clear()
        auth_core.login_rate_limiter.reset()


def test_login_success_sets_cookie_flags_hashes_token_and_returns_user(auth_env):
    client = auth_env["client"]
    db = auth_env["db"]
    emp = auth_env["emp"]

    assert emp.password_hash.startswith("$argon2id$")

    resp = client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["user"] == {
        "id": str(emp.id),
        "email": "employee@acme.invalid",
        "full_name": "Alice Employee",
        "role": "employee",
        "effective_roles": ["employee"],
    }
    assert "expires_at" in body

    set_cookie = resp.headers["set-cookie"]
    assert "knexus_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Path=/" in set_cookie
    assert "Max-Age=28800" in set_cookie
    assert "Secure" in set_cookie

    raw_token = client.cookies.get("knexus_session")
    assert raw_token and len(raw_token) >= 32
    stored = next(iter(db.sessions.values()))
    assert stored.token_hash != raw_token
    assert stored.token_hash == hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def test_cookie_secure_false_omits_secure_attribute(auth_env, monkeypatch):
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    resp = auth_env["client"].post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert resp.status_code == 200
    set_cookie = resp.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "Secure" not in set_cookie


def test_login_failures_return_identical_generic_401_and_verify_dummy_hash(auth_env, monkeypatch):
    client = auth_env["client"]
    db = auth_env["db"]
    emp = auth_env["emp"]
    org = auth_env["org"]

    verify_calls = []
    real_verify = auth_core.verify_password

    def spy_verify(h, p):
        verify_calls.append(h)
        return real_verify(h, p)

    from app.api.v1.endpoints import auth as auth_endpoint
    monkeypatch.setattr(auth_endpoint, "verify_password", spy_verify)

    cases = [
        ("unknown-org", "employee@acme.invalid", "correct-horse-battery-staple"),
        ("acme", "unknown@acme.invalid", "correct-horse-battery-staple"),
        ("acme", "employee@acme.invalid", "wrong-password-123"),
        ("acme", "nopass@acme.invalid", "correct-horse-battery-staple"),
    ]
    details = set()
    for slug, email, pw in cases:
        auth_core.login_rate_limiter.reset()
        r = client.post(
            "/api/v1/auth/login",
            json={"organization_slug": slug, "email": email, "password": pw},
        )
        assert r.status_code == 401
        data = r.json()
        assert data["code"] == "INVALID_CREDENTIALS"
        assert data["request_id"] == r.headers["x-request-id"]
        details.add(data["detail"])

    emp.is_active = False
    auth_core.login_rate_limiter.reset()
    r_inactive_user = client.post(
        "/api/v1/auth/login",
        json={"organization_slug": "acme", "email": "employee@acme.invalid", "password": "correct-horse-battery-staple"},
    )
    assert r_inactive_user.status_code == 401
    assert r_inactive_user.json()["code"] == "INVALID_CREDENTIALS"
    details.add(r_inactive_user.json()["detail"])

    emp.is_active = True
    org.is_active = False
    auth_core.login_rate_limiter.reset()
    r_inactive_org = client.post(
        "/api/v1/auth/login",
        json={"organization_slug": "acme", "email": "employee@acme.invalid", "password": "correct-horse-battery-staple"},
    )
    assert r_inactive_org.status_code == 401
    assert r_inactive_org.json()["code"] == "INVALID_CREDENTIALS"
    details.add(r_inactive_org.json()["detail"])

    assert len(details) == 1
    assert len(verify_calls) == 6
    assert db.sessions == {}


def test_me_and_logout_revoke_and_invalid_sessions(auth_env):
    client = auth_env["client"]
    db = auth_env["db"]

    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me").json()["code"] == "UNAUTHENTICATED"

    r_empty_logout = client.post("/api/v1/auth/logout", headers={"X-KNEXUS-CSRF": "1"})
    assert r_empty_logout.status_code == 204

    login_r = client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert login_r.status_code == 200
    cookie_val = client.cookies.get("knexus_session")
    sess = next(iter(db.sessions.values()))
    initial_last_seen = sess.last_seen_at

    me_r = client.get("/api/v1/auth/me")
    assert me_r.status_code == 200
    assert me_r.json()["email"] == "employee@acme.invalid"
    assert sess.last_seen_at >= initial_last_seen

    logout_r = client.post("/api/v1/auth/logout", headers={"X-KNEXUS-CSRF": "1"})
    assert logout_r.status_code == 204
    assert "Max-Age=0" in logout_r.headers["set-cookie"]
    assert sess.revoked_at is not None

    client.cookies.set("knexus_session", cookie_val)
    me_after = client.get("/api/v1/auth/me")
    assert me_after.status_code == 401
    assert me_after.json()["code"] == "UNAUTHENTICATED"

    docs_after = client.get("/api/v1/documents")
    assert docs_after.status_code == 401
    assert docs_after.json()["code"] == "UNAUTHENTICATED"


def test_expired_session_and_deactivated_user_or_org_kill_sessions(auth_env):
    client = auth_env["client"]
    db = auth_env["db"]
    emp = auth_env["emp"]
    org = auth_env["org"]

    client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    sess = next(iter(db.sessions.values()))

    orig_exp = sess.expires_at
    sess.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/documents").status_code == 401

    sess.expires_at = orig_exp
    assert client.get("/api/v1/auth/me").status_code == 200
    emp.is_active = False
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/documents").status_code == 401

    emp.is_active = True
    assert client.get("/api/v1/auth/me").status_code == 200
    org.is_active = False
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/documents").status_code == 401


def test_role_change_in_db_takes_effect_on_next_request(auth_env):
    client = auth_env["client"]
    emp = auth_env["emp"]
    doc_mgr = auth_env["doc_mgr"]

    client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert client.get(f"/api/v1/documents/{doc_mgr.id}").status_code == 403

    emp.role = "manager"
    me_r = client.get("/api/v1/auth/me")
    assert me_r.status_code == 200
    assert me_r.json()["role"] == "manager"
    assert me_r.json()["effective_roles"] == ["manager", "employee"]
    assert client.get(f"/api/v1/documents/{doc_mgr.id}").status_code == 200

    emp.role = "employee"
    assert client.get(f"/api/v1/documents/{doc_mgr.id}").status_code == 403


def test_employee_session_isolated_from_manager_docs_list_read_and_query(auth_env):
    client = auth_env["client"]
    doc_emp = auth_env["doc_emp"]
    doc_mgr = auth_env["doc_mgr"]

    client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )

    list_r = client.get("/api/v1/documents")
    assert list_r.status_code == 200
    assert [d["id"] for d in list_r.json()["data"]] == [str(doc_emp.id)]
    assert list_r.json()["meta"]["total"] == 1

    assert client.get(f"/api/v1/documents/{doc_emp.id}").status_code == 200
    assert client.get(f"/api/v1/documents/{doc_mgr.id}").status_code == 403

    query_r = client.post(
        "/api/v1/query",
        headers={"X-KNEXUS-CSRF": "1"},
        json={"question": "What is the policy and bonus schedule?", "top_k": 5},
    )
    assert query_r.status_code == 200
    cited_doc_ids = {c["document_id"] for c in query_r.json()["citations"]}
    assert str(doc_mgr.id) not in cited_doc_ids
    assert cited_doc_ids == {str(doc_emp.id)}


def test_csrf_required_on_state_changing_requests_and_cors_allows_csrf_header(auth_env):
    client = auth_env["client"]

    for method in ("POST", "PUT", "PATCH", "DELETE"):
        r = client.request(
            method,
            "/api/v1/auth/logout",
            headers={"Origin": "http://localhost:5173"},
        )
        assert r.status_code == 403
        assert r.json()["code"] == "CSRF_REQUIRED"
        assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert r.headers.get("access-control-allow-credentials") == "true"

    r_query = client.post("/api/v1/query", json={"question": "test"})
    assert r_query.status_code == 403
    assert r_query.json()["code"] == "CSRF_REQUIRED"

    preflight = client.options(
        "/api/v1/query",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-KNEXUS-CSRF",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert preflight.headers.get("access-control-allow-credentials") == "true"
    assert "x-knexus-csrf" in preflight.headers.get("access-control-allow-headers", "").lower()

    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(BACKEND_CORS_ORIGINS=["*"])


def test_rate_limit_five_failures_per_ip_email_per_15_minutes(auth_env, monkeypatch):
    client = auth_env["client"]
    now_box = [1000.0]
    limiter = auth_core.LoginRateLimiter(time_fn=lambda: now_box[0])
    from app.api.v1.endpoints import auth as auth_endpoint
    monkeypatch.setattr(auth_endpoint, "login_rate_limiter", limiter)

    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            json={
                "organization_slug": "acme",
                "email": "employee@acme.invalid",
                "password": "wrong-password",
            },
        )
        assert r.status_code == 401

    r6 = client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert r6.status_code == 429
    assert r6.json()["code"] == "TOO_MANY_ATTEMPTS"

    r_other = client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "manager@acme.invalid",
            "password": "manager-very-long-password",
        },
    )
    assert r_other.status_code == 200

    now_box[0] += 15 * 60 + 1
    r_unlocked = client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    assert r_unlocked.status_code == 200


def test_caller_identity_rejected_in_session_mode(auth_env):
    client = auth_env["client"]
    client.post(
        "/api/v1/auth/login",
        json={
            "organization_slug": "acme",
            "email": "employee@acme.invalid",
            "password": "correct-horse-battery-staple",
        },
    )
    r = client.get("/api/v1/documents", headers={"x-role": "superadmin"})
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"


def test_demo_mode_remains_unchanged_without_cookies_or_csrf(monkeypatch):
    db = InMemoryAuthSession()
    monkeypatch.setattr(settings, "AUTH_MODE", "demo")
    monkeypatch.setattr(settings, "DEMO_ACTOR_ROLE", "orgadmin")

    async def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_retrieval_service] = lambda: RetrievalService(
        FakeEmbedder(), minimum_similarity=0.35
    )
    app.dependency_overrides[get_generation_service] = lambda: _FakeGen()
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/documents").status_code == 200
            assert client.post("/api/v1/query", json={"question": "Hello?"}).status_code == 200
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_set_password_cli_validates_length_and_sets_argon2id_hash(monkeypatch, capsys):
    db = InMemoryAuthSession()
    org = Organization(id=uuid4(), name="Acme", slug="acme", is_active=True)
    user = User(
        id=uuid4(),
        org_id=org.id,
        email="cli@acme.invalid",
        full_name="CLI User",
        role="employee",
        is_active=True,
        password_hash=None,
    )
    db.add(org)
    db.add(user)

    with pytest.raises(ValueError, match="at least 12 characters"):
        await set_user_password(db, org_slug="acme", email="cli@acme.invalid", password="too-short")
    assert user.password_hash is None

    await set_user_password(db, org_slug="acme", email="cli@acme.invalid", password="valid-12-char-password")
    assert user.password_hash is not None
    assert user.password_hash.startswith("$argon2id$")
    assert auth_core.verify_password(user.password_hash, "valid-12-char-password") is True

    monkeypatch.setattr(getpass, "getpass", lambda prompt="": "short")
    rc = set_password_main(["--org-slug", "acme", "--email", "cli@acme.invalid"])
    assert rc == 1
    captured = capsys.readouterr()
    assert "short" not in captured.out
    assert "short" not in captured.err
