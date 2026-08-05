# Autopilot State — apex-intel

Maintained by the Claude(chief)/Codex(worker) autopilot. Claude rewrites this at the end of each run; keep it under ~80 lines.

## Current architecture

Multi-agent VC due-diligence platform: FastAPI backend (`backend/` — agents, orchestrator in `core/orchestrator/`, SQLAlchemy 2.0 async + Alembic, Pydantic v2 schemas, repository layer) + Next.js **16.2.7** frontend (`frontend/` — App Router, React 19.2, Tailwind v4, TanStack Query, NextAuth). Pipeline: URL/text → scrape/structure → analysis agents → contradiction audit → synthesis → scoring → stored memo, run as a FastAPI BackgroundTask with a 300s timeout and quota refund on failure. Two modes: `optimized` (3 LLM calls) and `full` (9 calls), chosen per-user by `core/feature_gates.py`. LLM is Gemini only (`google-genai`); tiers/prices are SSOT in `backend/core/subscription.py`; billing is provider-abstracted (`core/billing/`, Stripe adapter, webhook idempotency + audit trail).

## Repo rules that bind every run

- `.agents/AGENTS.md`: never replace/regenerate the favicon; preserve references to it.
- `frontend/AGENTS.md`: this Next.js version differs from training data — read `node_modules/next/dist/docs/` before writing frontend code.
- `frontend/CLAUDE.md` is just `@AGENTS.md` (shared rules between tools).

## Done

- 2026-07-05: Autopilot workflow established and smoke-tested. No product code changed by autopilot.
- 2026-08-04: Full repo audit by Claude Opus on ownership handover from Antigravity. Verified production healthy end-to-end; rebuilt `backend/.venv`; repointed the two local gitignored frontend env files from the dead Railway URL to Render. No product code changed.

## Production — verified healthy 2026-08-04

The Railway → Render/Neon migration is **complete and live**. End-to-end verified:

- Backend: `https://apex-intel-backend.onrender.com` → `/health` returns `{"status":"healthy","service":"Apex Intel"}`.
- Frontend: `https://apex-intel-nine.vercel.app` (Vercel `prj_f8hYE8xNv1doisz1gkFVr9Bb0z5V` / team `team_tA5pg3klB93wh57Z9OIE4VQi`) — the live bundle has the Render URL baked in, so Vercel's env var was updated correctly.
- CORS: preflight from the Vercel origin returns `access-control-allow-origin` for that exact domain.
- `MAINTENANCE_MODE` is off (unauthenticated POST returns 401 from auth, not 503).
- DB on Neon; all 14 tables matched Railway before cutover (2026-06-30).

Do **not** infer production config from the repo's env files — they are gitignored, local-only, and were stale for a month while production was fine.

**⚠️ `https://apex-intel.onrender.com` is a different product** (a competitive-intelligence marketing site). Its `/health` returns `{"status":"healthy"}` with **no** `service` field. Always verify a candidate backend URL by that field.

## Blocking — must clear before feature work

1. ~~Broken venvs~~ **fixed 2026-08-04.** `backend/.venv` rebuilt from `C:\Python314\python.exe` (3.14.6) with `requirements.txt` installed. `backend/venv` (the second, also broken) was left in place — delete it during hygiene. Test baseline: **29 passed, 4 failed, 2 skipped**.
2. ~~4 stale tests in `test_api.py`~~ **fixed 2026-08-04** by Codex (work order 1): `backend/tests/conftest.py` overrides `get_current_user`. Suite baseline is now **39 passed, 4 skipped, 0 failed**. The 4 skips all need a live Postgres and skip by design locally.

3. ~~**🔴 `POST /api/v1/analyze` broken in production**~~ — **fixed locally 2026-08-04** (work order 2), **NOT YET DEPLOYED**. `core/ratelimit.py` now exposes `get_rate_limit_key(request)` returning `"{tier}:{identity}"` and `get_user_rate_limit(key)` reading the tier back out; `main.py` uses it as the limiter's `key_func`. Buckets are now per-user instead of per-IP. Covered by `backend/tests/test_ratelimit.py`, including a contract test on the two parameter names. **This fix is uncommitted and unreleased — production is still 500ing on authenticated analyses until it ships.** Original diagnosis below for reference.
   `backend/core/ratelimit.py::get_user_rate_limit(request)` is passed to `@limiter.limit(...)` in `api/routes/analyze.py:76`. slowapi's `LimitGroup.__iter__` (`wrappers.py:~97`) only passes an argument when the provider's parameter is named **`key`**; otherwise it calls it with **zero arguments**. Ours names it `request`, so every evaluation raises
   `TypeError: get_user_rate_limit() missing 1 required positional argument: 'request'` → 500.
   - Verified identical in slowapi **0.1.9 and 0.1.10**, so it is not a version regression from the venv rebuild. Any version satisfying `requirements.txt` (`>=0.1.9`) hits it.
   - Unauthenticated requests return 401 first (FastAPI resolves dependencies before the decorated function runs), which is why the bug stayed invisible — and why it never showed up in tests until the auth mask was removed.
   - Introduced 2026-06-25 in `c71ce8c` ("Update favicon" — a mis-titled commit that also added rate limiting), 16 commits before HEAD, in the main line.
   - **Not** verified against live production: that needs a real user JWT, which the architect does not have. The local reproduction is definitive for the code path, and the decorator is unconditional.
   - **Fix needs a design decision, not a rename.** Renaming the parameter to `key` makes slowapi pass `key_function(request)` — i.e. the remote-address *string*, not the `Request` — so the header-based tier logic cannot work as written. Options: (a) a custom `key_func` that encodes user tier, (b) static limits on the decorator with tier enforcement moved into the route, (c) drop slowapi's callable-provider path and select the limit inside the handler.

## Known defects (found 2026-08-04, unfixed)

- `backend/config/settings.py`: `GOOGLE_CLIENT_ID` declared twice (L44 and L103); the second wins, silently overriding the default with `""`. `JWT_SECRET` and `JWT_SECRET_KEY` also coexist.
- `backend/api/routes/analyze.py`: `_get_current_phase` is annotated `report: Any` but `Any` is never imported. Latent only — `from __future__ import annotations` keeps it a string, so it bites only if something resolves the hints.
- `main.py` mounts every router inside bare `try/except ImportError` — a real import error in a route module silently removes the endpoints instead of failing startup.
- Docs contradict the code: README says Next.js 15 + OpenAI GPT-4o; SUBSCRIPTIONS.md says FREE=2/PRO_LITE=15/PRO=50 while `core/subscription.py` says 2/5/10 and omits PAY_PER_ANALYSIS.
- 54 `.pyc` files are tracked in git and show as permanently modified.
- `compare_db.py` (untracked, repo root) contains live Railway and Neon credentials in plaintext. `old_env.txt` likewise. Never let either into a commit or a Codex prompt.

## Next up (after blockers clear)

1. Repo hygiene: ~40 loose debug scripts + dumps at root; untrack `.pyc`; delete or vault the credential-bearing files.
2. Reconcile docs with code (README stack, SUBSCRIPTIONS.md limits, AI_ROUTING.md's `backend/api/services/ai/model_router.py` path that does not exist).
3. Replace remaining mocks: `MOCK_PIPELINE_PHASES` in `app/analysis/[id]/page.tsx`, `MOCK_COMPARISON_REPORTS` in `app/reports/compare/page.tsx`.
4. Multi-report compare V2 (>2 reports side by side).
5. Local LLM support via Ollama (installed on this machine; RTX 5060 8GB — small models only).

## Gotchas (this repo/machine)

- Codex sandbox cannot spawn processes here — Codex edits files only; Claude runs all tests/builds itself.
- Codex binary: `C:\Users\Sohan Mandal\AppData\Local\OpenAI\Codex\bin\<hash>\codex.exe` — resolve fresh, the hash changes on update.
- Repo has uncommitted `.pyc` noise in `git status`; don't mistake it for real changes.
