# Security model

This document separates implemented controls from required protections. [Project status](PROJECT_STATUS.md) records evidence; [Phase 1 contract](PHASE_1_CONTRACT.md) owns role vocabulary, identity boundaries and safe public errors.

## Current authorization and accounting boundary

As of 6 November 2026, supplied Naveed handoff requests authorize review only. Offline foundation (PR #16) added QuotaLedger and BlockedLiveDispatchPolicy to fail closed before HTTP dispatch, preventing unauthorized live calls ($0 spend preserved). Future generation integration must share this dispatch and quota control. CLI live/model/key gates and an envelope written into a ledger are not independent evidence of user authorization. No paid API use, billing activation or fallback is authorized. Keep secret delivery masked and explicit; process-environment-only lookup can miss Pydantic-loaded credentials.

Provider schemas do not replace canonical local validation or permission checks. Output/usage may be chargeable even when parsing fails. Future quota/budget enforcement needs durable atomic reservations shared across callers, safe crash recovery and unknown usage retained conservatively. Do not expose provider body text, secrets or unbounded headers through public errors.

## Hosted API boundary

For the Phase 1 demo, embeddings are computed locally using MiniLM (no document text is sent off-host for embedding; the Google hosted embedder is present in the codebase but kept off). Hosted generation sends only retrieved, authorized evidence to the Groq API. Review provider retention/training, region, acceptable data and cost before live calls; start with synthetic material. See [TRD](TRD.md).

Credentials stay on the backend, never in browser bundles, fixtures, Git, chat, logs or public errors. Do not copy secrets/data stores from the reference project. Preserve permission filtering, bounded deadlines/cancellation and typed failures; never silently fall back to local inference or another model.

Existing local adapters and the Ollama health probe are historical code, not hosted readiness/privacy evidence. Test credential failures, quotas/rate limits, timeouts and malformed responses with mocked HTTP; authorize real API checks separately.

## Current boundary

Implemented:
- Canonical public metadata rejects caller-supplied identity; the server demo actor expands effective roles.
- Composite foreign keys constrain same-tenant storage relationships.
- Generation accepts authorized evidence only, validates structured output/citation membership, sends evidence as untrusted data and preserves typed failures.
- Demo seeding rejects conflicting/inactive reserved records without automatic reactivation.

Not implemented in published main:
- Login/session/JWT authentication or PostgreSQL row-level security.
- Approval/execution controls, audit tables or append-only runtime permissions.
- Production readiness, rate limiting or a dependency lock/CI security workflow.

The Phase 1 backend implements server-demo-actor route checks and SQL-filtered retrieval. Covered tenant/role filtering and API scenarios passed against disposable PostgreSQL/pgvector with synthetic fixtures. This does not establish production authentication or live-model safety.

Root/health have no authentication. Health returns HTTP 200 with generic availability fields, so it is diagnostic rather than readiness. DEBUG enables SQL echo. Compose's current PostgreSQL mapping does not restrict the host interface, and its bootstrap admin is not a least-privilege application role.

Use local synthetic data only until these gaps are resolved. CORS, UI badges, valid foreign keys and a public health response do not establish access control.

## Retrieval and document access

Resolve active identity server-side; a demo actor is not a login substitute. Expand the canonical effective role hierarchy on the server; superadmin remains tenant-scoped unless an explicit audited cross-organization operation is authorized.

All reads/mutations must enforce current organization and permissions. Retrieval must join/check current parent-document access, completed/nondeleted state and active model before generation, including when a forbidden vector is the nearest neighbor. Do not rely on stale denormalized permissions.

A cross-tenant or absent document is 404; same-tenant role denial is 403 where the canonical resource contract requires it. Lists filter before pagination and counts. Upload/status access needs an eligible uploader/admin context. Files use private storage, validated type/signature/size, safe keys and parser/resource bounds.

## Authentication and sessions: Phase 2

Phase 2 slice 1 implements server-side opaque sessions (`AUTH_MODE="session"`; `AUTH_MODE="demo"` preserves Phase 1 synthetic actor behavior):
- Passwords are stored as Argon2id hashes (`users.password_hash` nullable; `null` cannot log in) via `argon2-cffi`, provisioned interactively via `python -m app.db.set_password --org-slug ... --email ...` (minimum 12 characters, never argv/env). Unknown users verify a dummy Argon2id hash to equalize timing and return identical generic `401 INVALID_CREDENTIALS`.
- Login generates a `secrets.token_urlsafe(32)` opaque token, persists only its SHA-256 hex digest in `auth_sessions.token_hash`, and sets an `HttpOnly`, `SameSite=Lax`, `Path=/` cookie (`knexus_session`, `Max-Age = SESSION_TTL_MINUTES * 60`, `Secure = COOKIE_SECURE`). No JWTs or browser token storage are used.
- Every request in `session` mode resolves the persisted session (`revoked_at IS NULL` and `expires_at > now`), requires both `user.is_active` and `organization.is_active`, updates `last_seen_at`, and builds `ActorContext` from the current database `user.role` (never cached). Logout sets `revoked_at` immediately and clears the cookie.
- Abuse and CSRF controls: 5 failed logins per `(client IP, email)` per 15 minutes return `429 TOO_MANY_ATTEMPTS`; every state-changing request (`POST`/`PUT`/`PATCH`/`DELETE` except `/api/v1/auth/login`) in `session` mode requires `X-KNEXUS-CSRF: 1` (`403 CSRF_REQUIRED`) with explicit credentialed `BACKEND_CORS_ORIGINS` (wildcard `*` rejected). Caller-supplied identity fields remain rejected (`422`).

## Prompt and output threats

Question/evidence are data. Preserve structured source boundaries; do not execute model-generated commands/SQL or accept model-provided tenant/access decisions. Keyword filters such as deleting evidence containing 'user input:' and generic numeric comparisons are not valid defenses or conflict reasoning.

Require strict answer/abstention schema, inline markers and evidence membership. Provider errors and malformed output remain failures. Prompt separation and structural validation cannot prove instruction-injection resistance or factual support; evaluate adversarial evidence and unsupported claims separately.

## Governed actions: Phase 2

Only server-registered typed sandbox handlers are allowed. Before execution:
1. Validate requester, tenant, tool/version, target and arguments.
2. Persist one canonical immutable envelope and reviewed integrity binding.
3. Authorize the approver and recheck expiry, current policy and exact envelope.
4. Atomically claim the proposal once using transactional/conditional state changes.
5. Execute only the claimed payload with idempotency protection.
6. Verify the resulting state and record success, failure or inconclusive outcome.
7. Preserve safe append-only audit events.

A bare hash does not prevent changes to both payload/hash, replay or a race. Test tampering, expired/rejected/missing approvals, concurrent claims, duplicate retries, authorization changes and partial execution/audit failures. Do not add arbitrary external handlers to the first workflow.

## Audit and operational policy

Separate migration administration from least-privilege runtime credentials. Append-only audit needs database permissions as well as application rules; a table name alone is not immutability. Minimize/redact private queries, evidence, credentials and provider diagnostics.

Database verification uses only approved disposable resources; [testing guidance](../backend/tests/README.md) owns the isolation/cleanup rules. Secrets, real uploads and full corpora stay out of Git.

## Required negative evidence

Verify cross-tenant parent rejection and request isolation independently; restricted direct reads/lists/retrieval; permissions changed after indexing; failed/deleted/partial documents excluded; prompt injection; unavailable/timeout/malformed generation; inactive identity; and governed-action tamper/expiry/replay/concurrency cases.

The backend baseline has persistence constraint and offline generation-boundary evidence. Covered tenant/role SQL filters and API scenarios are verified against disposable PostgreSQL/pgvector with synthetic fixtures; live provider behavior and production authentication remain unverified. No general security guarantee follows from these tests.
