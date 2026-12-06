# KNEXUS Project Status

**Date**: 6 December 2026

## Phase status
- **Phase 1**: Complete, signed off 1 December 2026 (PR #37).
- **Phase 2** (in progress):
  - Server-side session login backend merged (PR #38, 3 Dec): Argon2id password hashes, opaque HttpOnly cookie `knexus_session` (only its SHA-256 hash is stored in `auth_sessions`), `X-KNEXUS-CSRF: 1` header on mutations, 5 failed logins per `(IP, email)` per 15 min, endpoints `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, and `AUTH_MODE=demo|session` (default `demo`).
  - Demo users seed for `employee` and `manager` merged (PR #39, 4 Dec).
  - Frontend login and logout UI with `VITE_AUTH_MODE=demo|session` merged (PR #40, Zaid, 6 Dec).
  - Demo status: still runs in `AUTH_MODE=demo`; session mode is built but not switched on.
  - Not started: append-only audit log, governed sandbox action.

## Merged PRs
- **PR #15** (Naveed): Hosted generation evaluation harness and adapter corrections.
- **PR #21** (Hassan): Generation wiring, atomic QuotaLedger, UTC normalization, CI + CODEOWNERS, docs cleanup.
- **PR #23** (Zaid): Vite/React 19 dashboard in `frontend/app` (documents and assistant views, mock mode).
- **PR #26** (Hassan): CI Hugging Face tokenizer cache and pre-download step for offline tests.
- **PR #27** (Hassan): Demo runbook, status sync, and demo role setting.
- **PR #28** (Naveed): Offline hosted end-to-end demo path test (Google + Groq, mocked HTTP).
- **PR #29** (Hassan): Demo seed command (`python -m app.db.demo_seed`), port 8002, manager run.
- **PR #30** (Hassan): Server-approved live dispatch policy and controlled opt-in mechanism.
- **PR #31** (Hassan): Ingestion concurrency lock, rate-limit cooldown, and Groq pacing.
- **PR #33** (Naveed): Tolerant answer scoring (`expected_fact_any`) and similarity calibration for `run_demo.py`.
- **PR #25** (Zaid): Frontend Phase 1 delivery (live API integration, contracts, TanStack Query, error boundaries).
- **PR #35** (Zaid): Frontend assistant workspace and citation card UI polish.
- **PR #37** (Hassan): Phase 1 completion sign-off and runbook/status updates (1 Dec).
- **PR #38** (Hassan): Phase 2 slice 1 server-side session login, CSRF, rate limiting, and `set_password` CLI (3 Dec).
- **PR #39** (Hassan): Seed `employee` and `manager` demo users for session login (4 Dec).
- **PR #40** (Zaid): Frontend login and logout flows with `VITE_AUTH_MODE=demo|session` (6 Dec).
- **PR #41** (Hassan): Docker Compose deployment, hardening, backups, nginx config, and Groq 4xx/reasoning fixes (6 Dec).

## Continuous Integration (CI)
- **Backend CI**: Passing on `main` (all offline tests, persistence, and Phase 1 contract checks pass).
- **Frontend CI**: Passing on `main` (typecheck, lint, and contract tests pass).

## Deployment
- **Docker Compose project `knexus`** (PR #41, 6 Dec) on the home server:
  - `knexus-postgres`: `pgvector/pgvector:0.8.7-pg16-bookworm`, internal network only, no published port.
  - `knexus-backend`: Python 3.12 slim, CPU torch, `127.0.0.1:8002`.
  - `knexus-frontend`: Vite static build on unprivileged nginx, `127.0.0.1:5174`.
- Containers run non-root with `cap_drop: ALL` and healthchecks.
- Daily backup (`pg_dumpall` + uploads, 7-day retention) runs via a systemd user timer at 03:15.
- Nginx site config is at `deploy/nginx/knexus.alphalabs.nurexia.co.conf` (not live yet; public access waits on a tunnel). Access today is via SSH tunnel to `localhost:5174`.

## Model policy
- Embeddings: Google `gemini-embedding-001` at 384 dimensions via `outputDimensionality`, in `backend/app/services/ingestion/embedding.py`.
- Generation: Groq `openai/gpt-oss-120b` with `GENERATION_REASONING_EFFORT=low` and `GENERATION_MAX_TOKENS=1024`. Provider 4xx error bodies are logged without keys or model output.
- The browser only calls the KNEXUS backend, never a provider, and holds no keys.
- Local MiniLM (`sentence-transformers/all-MiniLM-L6-v2`) and the fake generator are for tests and CI only.
- No automatic retries or fallback between providers. No paid usage without Hassan's approval.

## Verification evidence (6 Dec)
- **6 December 2026 (Docker stack)**:
  - `12/12` demo questions passed (`8` employee, `4` manager), including `4` correct abstentions; the `employee` role is correctly blocked from the salary roster.
  - Upload of a DOCX was ingested in ~11 s and answered with a correct citation.
  - `421` offline backend tests pass.

### Earlier verification
- **2026-11-07**: Local test mode (MiniLM + fake generator) verified live.
- **2026-11-14**: Full hosted provider rehearsal on server (`192.168.1.92`):
  - 12/12 demo question evaluation suite passed in live mode (Google `gemini-embedding-001` + Groq `openai/gpt-oss-120b`).
  - Browser UI verified live end-to-end (`http://192.168.1.92:5174`).
  - Ingested 45-page real text PDF in 11.5s using `TOKEN_COUNT_BYTE_BOUND_SKIP=true` (47 chunks).
  - Clean demo database `knexus_demo` created, seeded, and verified with all 5 demo documents in `complete` status.
- **2026-11-26**: Server rebuilt after reboot (permanent worktree); Hassan's browser test passed: upload, cited answers, abstention, scanned-PDF rejection.

## Known limits
- No OCR: scanned/image PDFs are rejected at upload.
- ~30 s pacing between answers on the Groq free tier.
- Generic processing-error message in the UI.

## Next steps
1. Switch the demo to session login (`AUTH_MODE=session`).
2. Implement append-only audit log.
3. Implement governed sandbox action.
4. Go live via `deploy/nginx/knexus.alphalabs.nurexia.co.conf` when the tunnel is ready.

## Branch Policy
- The only remote branches are `main`, `dev-hassan`, `dev-naveed`, and `dev-zaid`.
- Members open PRs from their own branch; only Hassan merges into `main` and teammate branches.
