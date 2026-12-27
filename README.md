# Twiggy + Genie

AI-assisted food ordering: a Twiggy commerce backend (FastAPI +
PostgreSQL), a remote authenticated MCP server at `/mcp`, and Genie —
Twiggy's own web agent — that orders through the same MCP tools a user
could use from Claude, ChatGPT, Gemini, or any MCP client.

> India AI Open, Round 2 — AI Engineer (Build). Problem statement:
> `project-docs/twiggy_genie_problem_statement.md`. Master operating
> instructions: `project-docs/instruction.md`.

## Status (2026-12-27)

| Area | State |
|---|---|
| Commerce backend (services) | ✅ Implemented + DB-tested: search, menu, cart, preview, approval, placement, track/cancel |
| Auth & profiles | ✅ Hashed opaque tokens, gated eval-token endpoint, profile read/update, **password signup/login (Argon2id) + browser sessions/CSRF/CORS (DEC-019)** |
| Catalogue | ✅ 120 restaurants / 3,000 dishes seeded locally from supplied dataset, original IDs preserved |
| Order simulator | ✅ Persisted lifecycle PLACED → … → DELIVERED, one step per tick |
| MCP server (`/mcp`) | ✅ Implemented: exactly 8 tools over authenticated Streamable HTTP, verified with our own Python MCP client (MCP Inspector run still pending) |
| Genie agent + frontend | ✅ Genie answers via MCP with fast failover (DEC-021/022, Flash-Lite primary DEC-023); React UI shipped: chat + tool trace, cart, profile, checkout approval, order tracking (DEC-024) |
| Evaluation | ✅ All 40 intents run in 3 layers + red team (service 57✓/0✗, MCP 49✓/0✗, Genie 22✓/10✗/43 blocked, red team 8/8) — see `docs/EVALUATION_REPORT.md` |
| Bonus | ✅ Hinglish understanding, time-of-day + weather-aware suggestions, voice input (mic button, transcript-to-composer) — DEC-031 |
| Deployment | ✅ Live at https://twiggy-genie-lucu.onrender.com (Render free + Neon free Postgres; `/health` + `/ready` verified 2026-12-27; local Postgres for development) |

Tests: `191 passed` (131 unit + 60 integration) after DEC-031 bonus features
(earlier: WU-9 Genie deterministic guards DEC-030, WU-8 contract
variations DEC-029, WU-6 evaluation runner, DEC-026/027 chat-flow
fixes, DEC-017 guardrails, DEC-019 password auth, DEC-021/022 failover,
DEC-023 model A/B). Live at https://twiggy-genie-lucu.onrender.com (Render free + Neon free).
Docker image verified locally (build + migrate + seed + MCP smoke).
Latest work: DEC-031 bonus features + WU-9 round-2 Genie guards.
See `docs/PROJECT_STATE.md` for the evidence-backed state
and `docs/IMPLEMENTATION_CHECKLIST.md` for the phase plan.

## Architecture in one paragraph

Clients (Genie or external MCP hosts) call the remote MCP server over
Streamable HTTP with a per-user bearer token. The server derives an
immutable `UserContext` from the token, dispatches to shared commerce
services, and those services — never the LLM — enforce diet, allergen,
budget, availability, price, preview/consent, and replay rules against
PostgreSQL. Genie is a genuine MCP client over HTTP: its model proposes
tool calls, the backend validates them, and placement requires explicit
human approval in the UI (DEC-011).
Full design: `ARCHITECTURE.md` (Rev 9). Decisions: `docs/DECISIONS.md`.

## Run it locally (development)

Prerequisites verified locally: Python 3.14, uv, Node 26/npm, and a
local PostgreSQL (developed against Postgres.app on `localhost:5432`).

```sh
# Backend environment (never commit .env — it is gitignored)
cp .env.example backend/.env   # then set DATABASE_URL etc. locally

cd backend
uv sync
uv run alembic upgrade head                       # migrations 0001-0004
uv run python scripts/seed_catalogue.py --apply   # APPROVE SEED decision required in this project
uv run pytest tests/unit tests/integration -q     # currently 167 passed
uv run uvicorn twiggy_genie.main:app --reload     # /health, /ready, /api/profile, /api/eval/token
```

Frontend (development mode proxies `/api` to the backend on :8000):

```sh
cd frontend
npm install
npm run dev        # http://localhost:5173
npm run build      # production build into frontend/dist
npm run lint
npx vitest run     # frontend unit/component tests
```

Production serving is same-origin: set `FRONTEND_DIST_DIR` to the built
`frontend/dist` directory and the backend serves the SPA itself
(DEC-024); leave it unset for API-only local runs.

Creating a dev database (example used in development):

```sql
CREATE DATABASE twiggy_genie_dev;
-- DATABASE_URL=postgresql+psycopg://<user>@localhost:5432/twiggy_genie_dev
```

## Getting a test token

`POST /api/eval/token` now follows the problem-statement shape
(`{diet, allergens, city, budget?}` → `{"token": …}`), but it is
**disabled unless `EVAL_TOKEN_ENABLED=true`** — by default it returns
404 so it cannot mint anonymous accounts. Locally, either enable it in
your gitignored `backend/.env` for testing, or provision a demo user:

```sh
cd backend && uv run python scripts/create_demo_user.py --diet veg --city Bengaluru
# prints the raw token once; only its SHA-256 hash is stored
```

Send it as `Authorization: Bearer <token>` for `/api/profile` and for
`/mcp` (all eight tools, per-user). The profile `budget` is a hard cap:
cart increases, preview, and placement all reject totals above it
(DEC-017).

Human accounts (DEC-019): sign up, then log in — the server sets an
HttpOnly session cookie and returns a `csrf_token` to send as the
`X-CSRF-Token` header on cookie-authenticated writes:

```sh
curl -i -c cookies.txt -X POST localhost:8000/api/auth/signup -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"a-long-enough-password","diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
curl -b cookies.txt localhost:8000/api/auth/me
```

## Dataset

Supplied data lives in `project-docs/dataset/` (120 restaurants,
3,000 dishes, 40 intents; schema in that folder's README — note its
`price_band`/`spice_level` ranges are superseded by the audited values
in DEC-007). Validate anytime with:

```sh
cd backend && uv run python scripts/validate_dataset.py
```

## Known limitations (honest)

- Fees/taxes are 0 and confirmation TTL is 5 minutes — working
  assumptions (DEC-006), not evaluator-confirmed.
- ETA travel uses trusted coordinates when present, otherwise a labelled
  city-centroid proxy derived from the dataset's own restaurant
  coordinates (`eta_basis`, DEC-017); profiles carry no personal
  coordinates, and no address is ever invented.
- Cancellation is allowed only in PLACED/ACCEPTED (DEC-009).
- The unauthenticated `/api/auth/me` probe on page load logs a benign
  401 in the browser console. All 40 intents were evaluated in 3 layers
  + red team (Phase 9); the Genie layer is the weakest (presentation-
  first behaviour, free-tier provider outages) — see
  `docs/EVALUATION_REPORT.md`. Not deployed yet (Phase 10).
- Eight restaurant descriptions contain prompt injections; they are
  seeded verbatim and treated strictly as untrusted data.

## Project rules

Every change is proposal-first with explicit owner approval; commits
land after every phase only on `APPROVE COMMIT`. See
`docs/AGENT_PERMISSION_POLICY.md`, `docs/SECURITY.md`, and
`docs/IMPLEMENTATION_CHECKLIST.md`.

## AI usage log

- Phases 0–6 (to 2026-12-27): AI coding agent implemented the audit,
  architecture revisions, backend foundation, auth, commerce services,
  and simulator under owner-approved, scoped patches; all test results
  above were observed from actual runs. Owner made all product,
  permission, commit, migration, and seed decisions.
- Phases 7–9 + WU-8 (2026-12-27): same agent built the MCP server/client,
  Genie orchestration, React frontend, the 40-intent evaluation runner,
  and the final contract-variation fixes (DEC-029) — every number above
  comes from an observed test/probe/eval run, including failures.
