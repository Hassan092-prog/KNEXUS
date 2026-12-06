# KNEXUS Project Status

**Date**: 7 November 2026
**Phase 1 Status**: In progress (not complete).

## Merged into `main`
- **PR #15** (Naveed): Hosted generation evaluation harness and adapter corrections.
- **PR #21** (Hassan): Generation wiring, atomic QuotaLedger, UTC normalization, CI + CODEOWNERS, docs cleanup.
- **PR #23** (Zaid): Vite/React 19 dashboard in `frontend/app` (documents and assistant views, mock mode).
- **PR #26** (Hassan): CI Hugging Face tokenizer cache and pre-download step for offline tests.
- **PR #24** (Naveed): 5 Acme demo DOCX files + 12 questions + demo runner (`backend/scripts/run_demo.py`).
- **PR #25** (Zaid): Frontend fixes (typecheck, test setup/pagination/upload-validation fixes, live env wiring).

## Continuous Integration (CI)
- **Backend CI**: Passing on `main` (all offline tests and Phase 1 contract checks pass).
- **Frontend CI**: Passing on `main` (after Zaid's PR #25 fixes).

## Open Pull Requests
- None for Phase 1 demo work remaining on the open-PR list (PR #24 and #25 merged with green CI).

## Model Policy
- All real AI usage goes through hosted APIs, called by the backend with server-held keys:
  - embeddings: Google gemini-embedding-001 at 384 dimensions via outputDimensionality, in backend/app/services/ingestion/embedding.py;
  - generation: Groq openai/gpt-oss-120b.
- The browser only calls the KNEXUS backend, never a provider, and holds no keys.
- Local models (MiniLM sentence-transformers/all-MiniLM-L6-v2) and the fake generator are for tests, CI and local development only. They are not the demo or production path.
- No automatic retries or fallback between providers. No paid usage without Hassan's approval.

## Dry-Run Verification Evidence
- **2026-11-07**: Local test mode (MiniLM + fake generator) verified live: health 200, DOCX upload 202, ingestion complete (3/3 chunks, 100%), document listed, query answered with real document citations [1].
- **2026-11-07** (final demo verification): **12/12 demo questions pass** (8 employee + 4 manager, including 4 correct abstentions); employee blocked from salary roster; DOCX ingest ~11 s; 45-page PDF in ~11.5 s; ~30 s per answer (Groq free tier); **421 backend tests** pass offline.

## Remaining Steps to Phase 1 Demo
1. Live demo with Google embeddings + Groq. It needs Hassan to set GOOGLE/GENERATION API keys on the server and a QUOTA_CAMPAIGN_ID.
2. Hassan signs off Phase 1.

## Branch Policy
- The only remote branches are `main`, `dev-hassan`, `dev-naveed`, and `dev-zaid`.
- Members open PRs from their own branch; only Hassan merges into `main` and teammate branches.
