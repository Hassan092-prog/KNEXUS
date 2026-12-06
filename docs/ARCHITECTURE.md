# Architecture

KNEXUS is a modular FastAPI application with PostgreSQL/pgvector persistence, hosted Google/Groq adapters, server-side session authentication, and a React/Vite frontend. [Project status](PROJECT_STATUS.md) records verified state; [ownership](TEAM_RESPONSIBILITIES.md) assigns modules.

## Model Policy
- Embeddings: Google `gemini-embedding-001` at 384 dimensions via `outputDimensionality`, in `backend/app/services/ingestion/embedding.py`.
- Generation: Groq `openai/gpt-oss-120b` with `GENERATION_REASONING_EFFORT=low` and `GENERATION_MAX_TOKENS=1024`. Provider 4xx error bodies are logged without keys or model output.
- The browser only calls the KNEXUS backend, never a provider, and holds no keys.
- Local MiniLM (`sentence-transformers/all-MiniLM-L6-v2`) and the fake generator are for tests and CI only.
- No automatic retries or fallback between providers. No paid usage without Hassan's approval.

## Implemented components

- `main.py` registers root, health, CORS (`allow_credentials=True`, explicit origins), CSRF header enforcement in `session` mode, request correlation IDs, and API routes. Startup logs initialization; shutdown disposes the async engine.
- Cached root-anchored `Settings` and the async SQLAlchemy/asyncpg database layer supply configuration and connectivity.
- Canonical Phase 1 schemas live in `contracts/phase1/models.py` and are re-exported by `app.schemas`.
- Authentication (`AUTH_MODE=demo|session`, default `demo`): session mode authenticates via `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/me` using Argon2id password hashes (`users.password_hash`), opaque `knexus_session` HttpOnly cookies (SHA-256 `token_hash` stored in `auth_sessions`), `X-KNEXUS-CSRF: 1` on state-changing requests, and 5 failed logins per `(IP, email)` per 15 min. Demo mode uses `build_demo_actor` for synthetic demo runs.
- `run_generation` awaits an injected concrete service and validates structured output and citation membership.
- Alembic migrations `0001` and `0002`, seven ORM tables (`organizations`, `users`, `auth_sessions`, `documents`, `document_chunks`, `embeddings`, `ingestion_jobs`), and explicit seed/password CLIs implement persistence. Ingestion processing and pgvector retrieval run in-process; background tasks are not durable.
- Frontend dashboard in `frontend/app` (Vite/React 19) with documents, assistant chat, and login/logout UI controlled by `VITE_AUTH_MODE=demo|session`.

## Ingestion and query flow

The document, auth, and query APIs are implemented with hosted Google embeddings and Groq generation.

~~~mermaid
flowchart LR
    UI["Zaid: frontend/app UI"] --> API["Hassan: auth/document/query API"]
    API --> JOB["Persist document + ingestion job"]
    JOB --> ING["Parse, preserve source, chunk"]
    ING --> EMB["Hosted Google embedder (gemini-embedding-001, 384-d)"]
    EMB --> DB["PostgreSQL + pgvector"]
    API --> RET["Authorize and retrieve"]
    RET --> QEMB["Hosted Google query embedding (gemini-embedding-001, 384-d)"]
    RET --> DB
    RET --> BOUNDARY["H01 run_generation"]
    BOUNDARY --> GEN["Naveed: structured generator"]
    GEN --> HOSTED["Hosted Groq generation (openai/gpt-oss-120b)"]
    GEN --> API
    API --> UI
~~~

Upload must commit document/job before returning accepted status. Retrieval checks the server-resolved actor, tenant, effective roles, current parent permissions, completion/deletion, and active embedding model/revision before supplying evidence. Empty/weak evidence abstains before inference.

Generation receives no authority over identity, database access or tools. It returns a canonical result or typed failure. The API builds public citations from retrieved metadata and returns a non-streaming response. See [Phase 1 contract](PHASE_1_CONTRACT.md); diagrams do not register endpoints.

## Persistence boundary

The [database document](DATABASE_SCHEMA.md) maps actual tables and constraints. Composite tenant foreign keys enforce consistent parent relationships across tenants. The HNSW index uses cosine distance over 384-dimensional vectors. Models and migrations are authoritative.

## Docker deployment

Docker Compose project `knexus` runs three hardened containers on the home server:
- `knexus-postgres`: `pgvector/pgvector:0.8.7-pg16-bookworm`, internal Docker network only (no published port).
- `knexus-backend`: Python 3.12 slim with CPU torch, bound to `127.0.0.1:8002`.
- `knexus-frontend`: Vite static build served by unprivileged nginx, bound to `127.0.0.1:5174`.

All containers run non-root with `cap_drop: ALL` and healthchecks. Daily backups (`pg_dumpall` + uploads, 7-day retention) run via a systemd user timer at 03:15. An nginx site config lives at `deploy/nginx/knexus.alphalabs.nurexia.co.conf` (not live yet; public access waits on a tunnel). Current access is via SSH tunnel to `localhost:5174`. The demo currently runs in `AUTH_MODE=demo`; session mode is built and ready to switch on.

## Later architecture

Append-only audit logging and one governed typed sandbox action remain Phase 2 work. An action will require server policy, an immutable reviewed envelope, authorized approval, expiry/replay/concurrency protection, execution-time recheck, idempotency, and outcome verification. The LLM only proposes.
