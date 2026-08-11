# Apex Intel — Rescue Plan

Owner: Claude (architect) · Implementation: Codex · Started 2026-08-11

## Root-cause thesis

The bug count is a **symptom, not the disease**. Three structural gaps produce it:

1. **No access-control layer.** There is no `middleware.ts` anywhere in the frontend. `dashboard` and `reports` call `useSession()` but never redirect on unauthenticated. `report/[id]` has no session handling at all. Every "protected" page renders for anonymous visitors; the only thing that stops them is an API 401, which triggers a forced `signOut` mid-render. That is exactly the "I can browse the site without signing in, then get bounced" behaviour.
2. **Errors are swallowed, so defects stay invisible until a user hits them.** `route.ts:96` catches a failed Google→backend token exchange and only `console.error`s, producing a session with no `accessToken` that looks valid. `main.py` mounts every router inside bare `except ImportError`, so a broken route module silently removes endpoints instead of failing startup. This is why the rate-limiter bug survived six weeks in production.
3. **Tests do not exercise the app.** Until 2026-08-04 no API test authenticated, so all of them stopped at 401. Four more skip whenever Postgres is absent, which is always locally. Nothing catches a regression.

Fixing symptoms one at a time will not converge. The phases below restore the missing layers in dependency order: **see failures → prevent unauthorised access → fix the flows → lock it down with tests.**

## Rules for every phase

- Claude specs, Codex implements, Claude verifies by running the suite and probing the deployed app. No phase is "done" on Codex's self-report.
- One work order per phase; escalate to a direct edit after ~2 corrective rounds.
- **Attribution: commits carry Sohan Mandal only.** No `Co-Authored-By`, no bot lines, ever.
- Never put `.env*`, `compare_db.py`, or `old_env.txt` contents into a Codex prompt.
- Every phase ends with: suite green, then a manual check of the specific user-facing flow it touched.

---

## Phase 0 — Ground truth: make failures visible

**Goal:** never debug blind again. Cheap, fast, unblocks every later phase.

- Remove the silent `catch` in `frontend/src/app/api/auth/[...nextauth]/route.ts` — a failed backend token exchange must surface as a real auth error, not a tokenless session.
- Replace the bare `except ImportError` router mounts in `backend/main.py` with real failures (or at minimum a startup-time log + `/health` degradation) so a broken route module cannot silently disappear.
- Confirm Sentry actually receives events in both frontend and backend; `SENTRY_DSN` is read at startup but has never been verified in production.
- Add a `/api/v1/diagnostics` (admin-only) returning: which routers mounted, DB connectivity, whether `GOOGLE_CLIENT_ID`/`JWT_SECRET_KEY`/`GEMINI_API_KEY`/`SERPER_API_KEY` are non-empty (booleans only — **never** the values).

**Accept:** a deliberately broken import fails startup loudly; a failed Google exchange shows a distinguishable error; diagnostics endpoint returns accurate booleans.

## Phase 1 — Access control (security hole)

**Goal:** unauthenticated users cannot reach authenticated surfaces. This is the reported bug and a genuine security gap.

- Add `frontend/src/middleware.ts` using NextAuth's middleware to protect `/dashboard`, `/analyze`, `/reports`, `/report/:path*`, `/analysis/:path*`, `/admin/:path*`, redirecting to `/login?callbackUrl=…`.
- Gate `/admin` on the `is_admin` claim, not merely on being signed in.
- Add session gating to pages that currently render regardless: `report/[id]` must wait for session hydration before firing `useReport`, so the first request is never sent tokenless.
- Stop the forced `signOut` on *every* 401 in `api-client.ts` — distinguish "no token yet" from "token rejected". The current behaviour turns any backend hiccup into a fake "session expired".

**Accept:** logged out, every protected URL redirects to `/login`; after login you land on the originally requested page; a non-admin hitting `/admin` is refused.

## Phase 2 — Auth flows

**Goal:** signup and signin work end to end, and failures say what went wrong.

- Diagnose the post-signup "Something went wrong" (the global `error.tsx` boundary catching a client exception). Signup itself succeeds — the crash is after registration, in the auto-`signIn` → `router.push(signInRes.url)` path.
- Verify the Google path against the deployed backend now that it is healthy; confirm Vercel has `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `NEXTAUTH_SECRET`, and `NEXTAUTH_URL` set to the production domain.
- Ensure `JWT_SECRET_KEY` on Render matches whatever minted existing sessions, or accept that all old sessions are invalidated and force a clean re-login.

**Accept:** fresh signup lands on the dashboard with no error boundary; Google sign-in completes; a wrong password gives a clear message, not a crash.

## Phase 3 — Report data path

**Goal:** "Failed to load report" resolved.

- Determine whether the failure is 401 (session timing — covered by Phase 1), 404 (ownership mismatch: `report.user_id` vs `current_user.id` after the Neon migration), or 500 (serialisation).
- The Phase 0 diagnostics and un-swallowed errors should make this immediate. `_build_full_report` is defensively written and catches `ValidationError` per-field, so 500 is the least likely.
- Check the 22 migrated reports still map to the right `user_id` values post-migration.

**Accept:** an owned report opens and renders; a report owned by someone else 404s; the reports list matches what the detail view can open.

## Phase 4 — Configuration correctness

- `backend/config/settings.py` declares `GOOGLE_CLIENT_ID` **twice** (L44, L103); the second silently wins with an empty default. `JWT_SECRET` and `JWT_SECRET_KEY` both exist — only one is used.
- Reconcile docs with code: README claims Next.js 15 + OpenAI GPT-4o (actually Next.js 16.2.7 + Gemini); `SUBSCRIPTIONS.md` claims FREE 2 / PRO_LITE 15 / PRO 50 (code says 2 / 5 / 10 and omits `PAY_PER_ANALYSIS`); `AI_ROUTING.md` points at `backend/api/services/ai/model_router.py`, which does not exist.
- `api/routes/analyze.py` annotates `report: Any` without importing `Any` (latent — `from __future__ import annotations` defers it).

**Accept:** no duplicate settings fields; docs match code; a config smoke test asserts required settings are non-empty in production mode.

## Phase 5 — Test harness that actually tests

**Goal:** regressions get caught here, not by Sohan in the browser.

- Stand up a real test database so the 4 permanently-skipped tests run. Note: models use PostgreSQL-specific `postgresql.UUID`/`postgresql.JSON`, so SQLite is not viable — use a disposable Postgres (Docker service in CI, or a dedicated Neon branch).
- Integration coverage for the flows that broke: auth (signup/login/Google), analyze submission, report fetch + ownership enforcement, rate-limit tiering.
- Extend `.github/workflows` to run the suite on every PR and **block merge on failure**. Currently CI only builds a Docker image and gates nothing.

**Accept:** 0 skipped tests locally with the test DB running; CI red on a deliberately broken commit.

## Phase 6 — Hygiene and secrets

- **Rotate the Railway and Neon credentials** sitting in plaintext in `compare_db.py`; `old_env.txt` likely holds more. Untracked, so nothing leaked — but the Railway ones belong to a torn-down service and the Neon ones are live.
- Delete `backend/venv` (broken, superseded by `.venv`).
- Untrack the 54 `.pyc` files and gitignore them.
- Move or delete the ~40 loose debug scripts and dumps at the repo root.
- Disable Dependabot at the GitHub account/repo level (nothing in the repo causes it).

---

## Sequencing rationale

0 → 1 → 2 → 3 must run in order: visibility makes the rest diagnosable, access control removes the 401-bounce noise that masks the real auth and report failures, and only then can 2 and 3 be judged fixed. Phases 4–6 are independent and can be interleaved or deferred. Phase 5 should land before any new feature work.

## Progress

### Phase 0 findings (2026-08-11) — the swallowed ImportError was hiding two dead routers

Removing `except ImportError: pass` immediately exposed that **two entire routers had never mounted in production**. Confirmed against the live service before the fix:

```
/api/v1/analyze/.../status  401  mounted
/api/v1/reports             401  mounted
/api/v1/auth/me             401  mounted
/api/v1/billing/upgrade     404  NEVER MOUNTED
/api/v1/admin/stats         404  NEVER MOUNTED
```

Root causes: `admin.py` imported `backend.db.session` (does not exist — `get_db` is in `backend.db.connection`), and `stripe` was never declared in `requirements.txt` despite `core/billing/stripe_adapter.py` importing it.

**Impact: nobody could pay.** Every billing endpoint 404'd, so the Upgrade button was dead. The admin dashboard never worked either. Both silent for the entire life of the deployment.

Note for future route audits: this FastAPI version represents included routers as `_IncludedRouter` objects with no top-level `.path`, so introspecting `app.routes` for paths gives a false "nothing mounted" reading. Probe with real ASGI requests instead — `scratchpad/probe_local.py` does this.

| Phase | Status | Notes |
|---|---|---|
| 0 — visibility | **done, merged, NOT LIVE** | 5/5 routers mount; diagnostics endpoint; auth errors surface. Merged as `d82b0a3`, but production still 404s on billing/admin — the Render deploy did not pick it up. |
| 1 — access control | **done, not deployed** | `middleware.ts` added; hooks session-gated; 401 sign-out narrowed. Verified against a real production build: all 6 protected routes 307 → `/login?callbackUrl=…`, all 4 public routes 200. |
| 2 — auth flows | not started | |
| 3 — report path | not started | |
| 4 — config | not started | |
| 5 — tests + CI | not started | |
| 6 — hygiene | not started | |
