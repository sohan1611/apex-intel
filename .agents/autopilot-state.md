# Autopilot State — apex-intel

Maintained by the Claude(chief)/Codex(worker) autopilot. Claude rewrites this at the end of each run; keep it under ~80 lines.

## Current architecture

Multi-agent VC due-diligence platform: FastAPI backend (`backend/` — Gemini agents, orchestrator in `core/orchestrator/`, SQLAlchemy 2.0 async + Alembic, Pydantic v2) + Next.js **16.2.7** frontend (`frontend/` — App Router, React 19.2, Tailwind v4, TanStack Query, next-auth v4 JWT). Pipeline runs as a BackgroundTask (300s timeout). Modes `optimized` (3 calls) / `full` (9), chosen by `core/feature_gates.py`. Tiers SSOT: `backend/core/subscription.py` (FREE 2/mo, PAY_PER_ANALYSIS credits, PRO_LITE 5, PRO 10). Billing provider-abstracted (`core/billing/`, Stripe adapter). Usage/refunds: `core/usage.py`; user-safe errors: `core/errors.py`.

## Repo rules that bind every run

- `.agents/AGENTS.md`: never replace/regenerate the favicon.
- `frontend/AGENTS.md`: read `node_modules/next/dist/docs/` before frontend code.
- Commits: author Sohan only — no Co-Authored-By, no tool/bot attribution.

## Production (as of 2026-12-10)

- Frontend Vercel `apex-intel-nine.vercel.app` → **402, account suspended until ~Jan 2**.
- Backend Render `apex-intel-backend.onrender.com` (`srv-d91u2qjsq97s73dt1990`), **autoDeploy OFF**. Live deploy = PR #1 (Aug 5). PRs #2, #3 merged to main but never deployed → billing/admin routes 404 live.
- DB Neon `hidden-violet-04405562`.
- `apex-intel.onrender.com` and `apexintel.app` are unrelated products.

## Done

- 2026-08-04: ownership audit, venv rebuild, rate-limit fix (shipped in PR #1).
- 2026-12-10 (branch `fix/launch-readiness`, commit e66ad60 + WO-8 working-tree changes, NOT pushed): WO-5..8 — report 500 for every completed report fixed; refunds on every failure path + stale-run reconciliation; sanitized errors; billing hardening; auth email normalization + Google linking (fail-closed); real data everywhere (no mocks in pipeline phases or compare); report page states + PDF export; public `/sample-report`; route protection incl. Compare; SEO (metadataBase, sitemap, robots); `.pyc` untracked. Verified: backend 76 passed/3 skipped vs Postgres; migrations from scratch; 19/19 API E2E; full browser walkthrough of the prod build.

## Next up

1. Push `fix/launch-readiness`, PR, merge; then ONE manual Render deploy of main (ships #2, #3 and this).
2. Stripe subscription lifecycle webhooks (cancel/renewal/payment_failed) — not handled yet.
3. Rename `middleware.ts` → `proxy.ts` (Next 16 deprecation, non-breaking).
4. CSP blocks Swagger `/docs` assets — relax for that path or disable docs in prod.
5. Docs vs code (README stack, SUBSCRIPTIONS.md limits); root debug-script cleanup.

## Needs human

- Render env: set `FRONTEND_URL=https://apex-intel-nine.vercel.app`; confirm `GOOGLE_CLIENT_ID` matches Vercel's (Google sign-in now returns 503 without it).
- Consider turning on Render autoDeploy for main.
- Vercel (once restored): optionally set `NEXT_PUBLIC_SITE_URL`.
- Stripe keys + price IDs on Render, otherwise UI says "Payments aren't live yet".
- Rotate credentials in `compare_db.py` / `old_env.txt`, then delete those files and the root dumps (`backup_a.dump`, `backup_b.sql`, `.neon`).
- Delete broken `backend/venv`.

## Gotchas

- Codex sandbox can't spawn processes and is denied writes to `frontend/src/middleware.ts` — Claude runs all verification and edits that file directly.
- Codex binary path hash changes on update — resolve fresh. Default model `gpt-6.2-sol`.
- `next start` warns under `output: standalone` but works for local checks; build and run with the SAME `NEXTAUTH_SECRET` or middleware rejects the session.
- Local walkthrough recipe: throwaway `postgres:17` on :55432 → `alembic upgrade head` → uvicorn :8765 → `next start -p 3100`.
