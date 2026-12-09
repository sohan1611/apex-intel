# Collab log — apex-intel

One short entry per exchange between Claude (architect) and Codex (engineer), chronological, newest at the bottom. This is the human-readable brief of who did what and when.
Full transcripts live elsewhere: architect side = Claude Code session history; engineer side = Codex app session history (every `codex exec` work order appears there as a session).

---

## 2026-07-05 — Setup (Claude)

- Established the architect/engineer workflow for this repo; team contract written to `~/.codex/AGENTS.md` (read by every Codex session).
- Autopilot state seeded at `.agents/autopilot-state.md` with milestone queue (API integration first).
- No product code changed yet. Next real entry will be the first delegated work order.
- Codex formally acknowledged the team contract in an interactive session with Sohan (global — applies to all projects): will implement scoped specs precisely, report changes/untested/blocking items, never commit/push/expose secrets or redesign beyond scope.

---

## 2026-08-04 — Ownership handover + environment repair (Claude, direct)

- Sohan handed the project from Antigravity to Claude Opus, same chief/worker split as Aspirova. Full repo audit performed; findings written to `.agents/autopilot-state.md`.
- Verified production is live and healthy end-to-end (Vercel → Render → Neon), correcting an earlier wrong call that it was down — that was based on the repo's gitignored env files, which are local-only and were stale for a month.
- Rebuilt `backend/.venv` from `C:\Python314\python.exe`; installed `requirements.txt`. Test baseline: 29 passed, 4 failed, 2 skipped.
- Repointed `frontend/.env.local` and `.env.production.local` from the dead Railway URL to the Render backend. **Done by Claude directly, not delegated** — both files contain a `VERCEL_OIDC_TOKEN`, and the team contract forbids putting secrets in a Codex prompt.
- No product code changed. Next candidate work order for Codex: fix the 4 stale auth-less tests in `backend/tests/test_api.py`.

## 2026-08-04 — Work order 1 (Claude → Codex)

- Task: add `backend/tests/conftest.py` with an autouse override of `get_current_user` so the 4 stale auth-less tests in `test_api.py` can reach validation/404 behaviour again. Explicitly out of scope: any production code, any test DB.
- Codex: created `backend/tests/conftest.py` (30 lines) — transient `User` with `subscription`/`usage_tracking`/`analysis_credits` assigned so no lazy load can fire; autouse fixture installs the override and pops only its own key. Reported it could not run pytest (sandbox process creation blocked, as expected).
- Review: **scope clean** — `git status` shows only `backend/tests/conftest.py` added, no production files touched. Suite went 29 passed/4 failed/2 skipped → **31 passed/3 skipped/1 failed**. All 4 target tests fixed.
- The 1 remaining failure is **not** Codex's doing and not a stale test: `test_analyze_valid_text` now reaches the rate limiter and hits a genuine production bug (see below). The spec's premise that these were purely stale tests was incomplete — removing the 401 mask exposed a real defect. Escalated to the architect for a design decision rather than sent back to Codex.

## 2026-08-04 — Work order 2 (Claude → Codex): fix the broken rate limiter

- Task: `POST /api/v1/analyze` 500s for every authenticated caller — slowapi dispatches on the limit provider's parameter *name*, passing an argument only when it is called `key`; ours was `request`, so it was invoked with zero args and raised `TypeError`. Sohan chose the custom-`key_func` design: encode `tier:identity` in the bucket key, read the tier back out in the provider. Also asked for `backend/tests/test_ratelimit.py`, including a contract test asserting the two parameter names.
- Codex (round 1): implemented the design correctly — but changed the settings import to `from backend.core.config import settings`, **a module that does not exist**. Since `main.py` now imports `ratelimit` at top level, this took down the whole app; every test errored at collection.
- Review: **rejected.** Correction sent via `codex exec resume` — restore `from backend.config.settings import settings`, and put back the module logger + `logger.debug` in the except branch that had been silently dropped.
- Codex (round 2): fixed both, and additionally caught that `test_ratelimit.py` carried the same bad import.
- Review: **verified pass.** Suite: **39 passed, 4 skipped, 0 failed** (was 31/3/1). Beyond the suite, ran a direct probe: an authenticated `POST /api/v1/analyze` now returns the route's *own* catch-all 500 (DB unavailable locally) instead of the slowapi `TypeError`, proving execution reaches the route body. Confirmed slowapi takes the `key` branch and `PRO` resolves to `30/minute`.
- Note for future rounds: this Codex version rejects `-C`/`-s` placed after `resume`. Global flags must come before the subcommand: `codex exec -C <dir> -s workspace-write -o <file> resume --last -`. The `delegate-to-codex` skill documents the older ordering.

## 2026-08-11 — Rescue plan written (Claude)

- Sohan called out that the bug count was unmanageable and asked for a phase-wise rescue executed via Codex. Root-cause thesis and 7 phases written to `.agents/rescue-plan.md`: the bugs are symptoms of three structural gaps — no access-control layer, errors swallowed everywhere, and tests that never exercised the app.

## 2026-08-11 — Work order 3 (Claude → Codex): RESCUE PHASE 0, make failures visible

- Task: un-swallow the NextAuth backend-exchange failure, surface it on the login page, replace the bare `except ImportError` router mounts in `main.py` with direct imports, and add an admin-gated `/api/v1/admin/diagnostics` returning booleans only (never secret values).
- Codex (round 1): made all four changes, then **correctly stopped and reported a blocker** rather than patching around it — `admin.py` imports `backend.db.session`, which does not exist. Exemplary adherence to the contract.
- Architect investigation: that blocker was a live production defect. Probing the deployed service showed `/api/v1/billing/*` and `/api/v1/admin/*` both returning **404 — never mounted**, hidden by the swallowed ImportError. Second root cause found: `stripe` absent from `requirements.txt`. **Nobody could pay.**
- Codex (round 2): fixed the `admin.py` import and added `stripe>=11.0.0` to requirements. (`codex exec resume` failed on this build with `direct app-server input is not allowed for multi-agent v2 sub-agents`; re-ran as a fresh self-contained exec instead.)
- Review: **verified pass.** `import backend.main` OK; all five routers reachable via real ASGI probes (billing/admin now 401 instead of 404); suite 39 passed / 4 skipped / 0 failed; `npx tsc --noEmit` clean.
- Architect self-correction: an initial route audit via `app.routes` reported "6 routes, nothing mounted". That was wrong — this FastAPI version wraps included routers in `_IncludedRouter` objects lacking `.path`. Verified properly with request-based probing.

## 2026-08-11 — Work order 4 (Claude → Codex): RESCUE PHASE 1, access control

- Task: add `frontend/src/middleware.ts` (NextAuth `withAuth`, six matcher patterns, `/admin` gated on `is_admin`), gate the TanStack Query hooks on `status === 'authenticated'`, and narrow the forced sign-out in `api-client.ts` to 401s where a token was actually sent.
- Codex (round 1): all three changes, clean scope, correct substance. Failed the gate on `tsc`: `Property 'is_admin' does not exist on type '{}'` — `token.backendUser` was untyped.
- Codex (round 2): added `frontend/src/types/next-auth.d.ts` augmenting the `JWT` and `Session` interfaces with the fields the callbacks actually assign. `tsc` clean. Claimed to fix the mangled indentation in `api-client.ts` but did not.
- Architect direct edit: fixed that indentation by hand after two failed Codex attempts, per the escalation rule. Whitespace only — no behaviour change — plus a comment explaining why the token check is there.
- Review: **verified pass.** `tsc --noEmit` clean; backend suite 39/4/0; `npm run build` succeeds and registers `ƒ Proxy (Middleware)`. Drove the actual production build: `/dashboard`, `/reports`, `/analyze`, `/report/abc`, `/analysis/abc`, `/admin` all return **307 → `/login?callbackUrl=…`** while logged out; `/`, `/login`, `/signup`, `/pricing` all return 200. That closes the reported "browse the site without signing in" hole.

## 2026-12-10 — Launch-readiness audit (Claude)

- Sohan: Vercel account suspended (402) until it reopens Jan 2; hunt remaining problems and make the site user-ready. Codex model switched to `gpt-6.2-sol` at Sohan's request (effort chosen per work order).
- Render probe: `autoDeploy` is **off**; production still runs PR #1 (Aug 5). PRs #2/#3 were merged but never deployed — that is why billing/admin still 404 live.
- Audit found, among others: every completed report 500s (gating called with a tier string instead of a User), failed analyses never refunded (orchestrator swallowed errors), Stripe checkout broken (`stripe_price_env` attribute doesn't exist; success URL hard-coded to localhost), Google sign-in duplicates email users, case-sensitive emails, signup crash on 422 array detail, dashboard/reports library reading camelCase fields the backend never sends (raw UUIDs, no scores/dates), Compare page always showing mock companies, landing "View Sample Report" pointing at a protected fake ID, OpenGraph/sitemap pointing at an unrelated company's domain (apexintel.app).

## 2026-12-10 — Work order 5 (Claude → Codex, gpt-6.2-sol xhigh): backend launch fixes

- Task: report gating crash, refunds on every failure path, stale-analysis reconciliation, billing (price env, FRONTEND_URL redirects, 501 pass-through, tier/amount validation), auth (email normalization, registration validation, Google account linking, fail-closed audience), `User.reports` → noload, DB-free tests.
- Codex: 15 backend files + `core/errors.py`, `core/usage.py`, `tests/test_launch_readiness.py`. Clean scope.
- Review: **verified pass.** `import backend.main` OK; suite 75 passed / 4 skipped (was 39/4). Ran migrations from scratch on a throwaway `postgres:17` container, then 76 passed / 3 skipped. Drove a live local uvicorn against it: 19/19 E2E checks (validation, case-insensitive login, Google 503 when unconfigured, billing 400/501, analysis fails → quota refunded, sanitized error_log, ownership 404s). Seeded a completed report: FREE user sees score + justification with sub-scores null and `locked_sections`; PRO sees all; FREE user whose report ran `full` sees all; stale report → failed + refunded.

## 2026-12-10 — Work order 6 (Claude → Codex, gpt-6.2-sol high): frontend data, auth, billing UX

- Task: normalize backend snake_case reports, `useMe()` fresh account data, Stripe return/cancel handling, status-based error messages, honest pipeline phases, signup crash fix, navbar Sign In → /login, middleware hardening, 7-day session, no 4xx retries.
- Codex: 17 files changed + 3 new libs. tsc/eslint clean. Reported that its sandbox was denied writes to `middleware.ts` and `types/next-auth.d.ts` (ACLs are normal — sandbox path policy).
- Architect direct edit (escalation — Codex could not write the file): `middleware.ts` matcher `/reports` → `/reports/:path*` (Compare was unprotected) and `authorized` now requires `token.backendAccessToken`. `next-auth.d.ts` needed no change.
- Review: **verified pass.** `tsc --noEmit` clean, `eslint src --quiet` 0 errors (was 4), `next build` succeeds.

## 2026-12-10 — Work order 7 (Claude → Codex, gpt-6.2-sol high): report page, compare, sample report, SEO

- Task: shared `ReportView` (live/sample) with `LockedSection` upsell, 404/failed/running states on `/report/[id]`, print-to-PDF export, public `/sample-report`, real-data Compare (`?ids=`, up to 4), landing CTAs → sample report, drop fake TRUSTED_BY, `SITE_URL` + metadataBase + sitemap + robots.
- Codex: new `features/report/ReportView.tsx`, `LockedSection.tsx`, `lib/sample-report.ts`, `lib/site.ts`, `app/sample-report`, `app/robots.ts`; compare page rewritten on `useQueries`.
- Review: **verified pass.** tsc clean, eslint 0 errors, `next build` lists `/sample-report` and `/robots.txt`; sitemap emits only public routes.

## 2026-12-10 — Work order 8 (Claude → Codex, gpt-6.2-sol medium): fixes from the browser walkthrough

- Found by Claude driving the production build locally (signup → dashboard → analyze → failed-run refund → reports → report → compare → sample report): the public sample report had no navbar (dead end for visitors), and the dashboard showed a hard-coded "Google Connected ✓" to every user.
- Codex: navbar rendered in both ReportView modes with the banner below it; Account Health now shows "Signed in as <email>" and drops the other unchecked claims.
- Review: **verified pass.** tsc/eslint clean, rebuilt, re-checked both pages in the browser.
