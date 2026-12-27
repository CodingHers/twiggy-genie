# Project State — Twiggy + Genie

## Last verified

2026-12-26 — Phase 0 read-only audit + Phase 1A foundation + Phase 1B local
migration + Phase 2A catalogue validation/seeder (dry-run) + Phase 2B local seed + Phase 3A auth core code + Phase 3B migration/auth tests + Phase 4A domain models/rules + Phase 4B commerce services + Phase 5 simulator + Phase 6 MCP server (see ARCH Rev 5/6/7,
`ARCHITECTURE.md` §27, and `DECISIONS.md` DEC-001…DEC-007). Hybrid DB
decision: local Postgres.app for development, Neon deferred to the
deployment phase under separate approval. First git commit deferred by
owner decision — repo still has 0 commits.

## Implemented and verified

- FastAPI app skeleton: `GET /health` (200, shape preserved) and
  `GET /ready` (honest 503 `not_configured` / `unreachable`, never faked).
- Settings via Pydantic Settings (`SecretStr` secrets); missing
  `DATABASE_URL` fails validation; secret absent from `repr`.
- Lazy async engine/session factory (importing the app needs no DB).
- Model registration for the 4 scaffold tables: `users`, `user_profiles`,
  `restaurants`, `dishes`.
- Alembic scaffolding (`alembic.ini`, async `env.py`, `script.py.mako`)
  and hand-written initial migration `0001_initial.py`.
- structlog logging setup with secret-key redaction.
- `.env.example` completed with placeholder keys only.
- Local dev database `twiggy_genie_dev` created on Postgres.app
  PostgreSQL 19 (`localhost:5432`); `backend/.env` written (gitignored,
  verified via `git check-ignore`) with the local `DATABASE_URL`.
- Migration `0001` applied to that local DB: `alembic current` =
  `0001 (head)`; tables `users`, `user_profiles`, `restaurants`,
  `dishes` (+ `alembic_version`), indexes, PK/FK/check constraints
  verified via `psql \dt` / `\d dishes`. No rows seeded.
- `GET /ready` returns 200 `{"status": "ready", "database": "ok"}`
  against the local DB (via TestClient).
- Phase 2A: catalogue validator (`catalogue/validation.py`) and idempotent
  seeder (`catalogue/seeder.py`, `scripts/seed_catalogue.py`) implemented
  and dry-run verified. Real dataset validates clean: 120 restaurants,
  3,000 dishes, 430 spice-zero, prices ₹92–706, JSON/CSV ID sets agree.
  Exact `Decimal` rupees→paise (floats rejected). Dry-run against the
  empty local DB reports insert=120/3,000, update=0, unchanged=0, and DB
  row counts confirmed still 0/0 afterwards.
- Phase 2B: catalogue seeded into local `twiggy_genie_dev` under
  `APPROVE SEED` — inserted 120 restaurants / 3,000 dishes, verified by
  DB queries (ID ranges R001–R120/D0001–D3000, 25 dishes/restaurant,
  430 spice-zero, 9 closed, `D0001.price_paise=34300`, 8 injection
  descriptions preserved verbatim). Rerun is a verified no-op
  (inserted=0, updated=0, unchanged=120/3,000). One seeder fix was made
  in this unit: ratings normalised to `Decimal` so DB `Numeric` values
  compare equal on rerun (float `4.1 != Decimal('4.10')`).
- Phase 3A (code only, DEC-008): `auth_tokens` model, opaque-token
  service (SHA-256 hash-at-rest, expiry/revocation), frozen
  `UserContext` + bearer dependency (identity only from token lookup),
  profile service (diet incl. `eggetarian`, allergen vocabulary, exact
  budget conversion, `profile_version` increment), gated
  `POST /api/eval/token` (404 unless `EVAL_TOKEN_ENABLED=true`;
  in-memory rate limiter), protected `GET/PATCH /api/profile`, migration
  `0002` (written, **not applied** — DB still at `0001`), demo-user
  script. DB-backed auth tests written in
  `tests/integration/test_auth.py`, runnable only after Phase 3B.
- Phase 3B: migration `0002` applied to local `twiggy_genie_dev`
  (`alembic current` = `0002 (head)`; `auth_tokens` schema verified via
  `psql`). DB-backed auth tests pass against real PostgreSQL: eval-token
  round-trip, hash-only storage, spoofed `user_id` ignored, expiry
  enforcement, cross-user isolation, profile version increment.
  Rollback proof executed: `downgrade 0001` dropped only `auth_tokens`
  (catalogue 120/3,000 verified intact), re-`upgrade head` restored it;
  final state `0002 (head)` with 0 token rows (8 disposable eval users
  created by the tests remain in the dev DB, without tokens).
- Phase 4A (code only, DEC-009): cart/cart_item, order_confirmation/
  order_approval, order/order_item/order_status_history models;
  deterministic `domain/rules.py` (DEC-002 diet matrix, allergens,
  availability, paise totals, high-value >₹2,000, DEC-003 ETA) and
  domain exceptions; migration `0003` written but **not applied**
  (local DB still at `0002`, heads = `0003`, offline SQL shows the 7
  new tables). Metadata now registers all 12 app tables.
- Phase 4B: migration `0003` applied locally (`0003 (head)`, 12 tables);
  shared commerce services implemented — restaurant search, menus,
  cart add/view/set/remove with locked cart + pending-preview
  invalidation, preview (hashed confirmation, snapshot, TTL),
  approval (version-bound, high-value ack gate), atomic placement
  (order + item snapshots + history, consumes confirmation/approval,
  clears cart), track/cancel (DEC-009 policy). Services flush only;
  callers own commit. Service-level flow
  search→menu→add→preview→approve→place→track verified incl. allergen/
  diet/closed traps, replay rejection, stale-profile invalidation.
  Two bugs found+fixed during verification: missing `await` on
  `_validated_lines` (preview + placement), and a test-side expired-ORM
  access after rollback.
- Phase 5: order simulator — pure state machine, `run_once` tick
  (SKIP LOCKED batch claim, one step per tick, history per transition,
  commit per batch) + poll loop in FastAPI lifespan (gated on settings,
  clean stop-event shutdown); placement sets `next_transition_at`
  (DEC-010 delays 30/60/90/120s, poll 2s). Verified: long-overdue order
  still advances one step, full chain to DELIVERED with 5 history rows,
  cancelled orders never advance, concurrent ticks create no duplicate
  history, persisted state survives engine reset (restart recovery).
- Phase 7B: Genie orchestration on PydanticAI (DEC-015, slim
  `[google,groq,mcp]==2.84.0`): per-run `MCPToolset` with auth-function
  tokens, policy hook (7-tool model allowlist excluding `place_order`,
  strict args, 8s tool timeout, preview capture), bounded loop
  (6 steps / 30s turn, Gemini→Groq fallback only before any tool
  execution), SSE `POST /api/chat`, approve/place routes (placement via
  fixed official-client MCP call after UI approval). Verified with
  scripted FunctionModel over the real MCP server: flow stops at
  `approval_required`, model place attempts rejected, allergen trap
  leaves no cart items. Live provider behaviour unverified (no key used).
- Phase 6: remote MCP server at `/mcp` (SDK `mcp` 2.4.1 `MCPServer`,
  stateless Streamable HTTP via per-lifespan `McpGateway` — SDK session
  manager is run-once per instance, spike-verified). `DbTokenVerifier`
  maps hashed opaque tokens to `AccessToken(subject=user_id)`;
  handlers build `UserContext` from subject only and dispatch to shared
  services. Exactly 8 tools with typed schemas (DEC-014); DEC-011
  external `place_order` semantics (`high_value_ack` flag, implicit
  approval created atomically when none exists); DEC-012 search change
  implemented in the shared service. Verified over real HTTP with our
  own Python MCP client: discovery=exactly 8, unauthenticated rejected,
  allergen trap `is_error`, preview→place, replay rejected, high-value
  ack gate, cross-user isolation, cancel. MCP Inspector independent run
  still pending (secondary).
- WU-1 (DEC-017, revised plan): profile budget is now a **hard cap**
  (min of explicit preview maximum and profile budget) enforced on cart
  increases, preview, and placement; ETA uses a labelled dataset
  city-centroid proxy (`city_centroid_proxy`, unknown city stays
  prep-only `travel_unavailable`); dishes expose `diet_ok`/
  `allergen_conflict` flags and rupee `price`; restaurant search gained
  `veg_only`/`max_price_paise`/`max_eta_minutes` and per-restaurant ETA.
  Verified: `uv run pytest tests/unit tests/integration -q` →
  **117 passed** (was 108). No migration, no install. Lint: ruff still
  reports pre-existing repo debt (67 notes at baseline); the one new
  unused import from this unit was removed.
- WU-2A (DEC-018): provider keys wired explicitly — `google_api_key`/
  `groq_api_key` Settings passed on `GoogleProvider`/`GroqProvider`
  objects (models take no `api_key` param in pydantic-ai 2.84.0, verified
  via DocsExplorer tag check + local inspection); missing key yields the
  typed not-configured SSE error; dead scaffold settings removed after a
  whole-backend grep; terminal SSE events now carry additive `usage`.
  Verified offline with dummy keys: **124 passed** (95 unit + 29
  integration). Zero live API calls; owner adds real keys next (WU-2B).
- WU-2D (DEC-022): fast failover — per-attempt budgets (primary 30s +
  12s first-event deadline, fallback gets the remainder of 90s),
  optional `LLM_THINKING` passthrough for Google models, and a
  read-only-aware fallback gate (blocked only by mutating tools,
  streamed text, or sourceless counter/usage signals). Offline spike
  first verified Helium/Flash-Lite construct in pinned PydanticAI 2.84
  (Helium profile incl. MINIMAL present). Verified: **131 passed**
  (100 unit + 31 integration). No live calls in this unit; Gemini-first
  retained, Groq stays fallback (two-account Groq pooling rejected —
  explicitly prohibited by Groq's AUP, verified 2026-12-27).

### Test commands and observed results (2026-12-26, local)

- `cd backend && uv run pytest tests/unit -q` → **6 passed**
  (4 config tests in `tests/unit/test_config.py`, 2 health/readiness tests
  in `tests/unit/test_health.py`).
- `uv run alembic heads` → `0001 (head)`.
- `uv run alembic upgrade head --sql` (offline) → SQL creates exactly
  `users`, `user_profiles`, `restaurants`, `dishes` + 2 indexes.
  **No migration has been run against any database.**
- Import smoke test with dummy `DATABASE_URL` → app imports OK.
- Phase 1B (2026-12-26): `CREATE DATABASE twiggy_genie_dev` →
  `uv run alembic upgrade head` → `0001 (head)`;
  `uv run pytest tests/unit tests/integration -q` → **7 passed**
  (6 unit + 1 PostgreSQL integration test in
  `tests/integration/test_db.py`, which skips cleanly with no DB configured).
- Phase 2A (2026-12-26): `uv run pytest tests/unit -q` → **14 passed**;
  `uv run python scripts/validate_dataset.py` → `VALID: no errors`;
  `uv run python scripts/seed_catalogue.py --dry-run` → insert=120/3,000,
  update=0, unchanged=0 (no writes; row counts verified 0/0).
- Phase 2B (2026-12-26): `uv run python scripts/seed_catalogue.py --apply`
  → inserted=120/3,000; `uv run pytest tests/unit tests/integration -q`
  → **18 passed** (14 unit + `test_db` + 3 seeder integration tests,
  including rerun idempotency).
- Phase 3A (2026-12-26): `uv run pytest tests/unit -q` → **28 passed**;
  `uv run alembic heads` → `0002 (head)` while `alembic current` on the
  local DB remains `0001` (migration not run); offline SQL includes
  `auth_tokens`; eval endpoint returns 404 with default settings in a
  smoke test. DB-backed auth integration tests not run in 3A.
- Phase 3B (2026-12-26): `uv run alembic upgrade head` → `0002 (head)`;
  `uv run pytest tests/unit tests/integration -q` → **39 passed**
  (28 unit + 11 integration incl. 7 auth tests); then
  `downgrade 0001` → table absent → `upgrade head` → `0002 (head)`;
  `test_db.py` re-passed; smoke: `/health` 200, `/ready` 200 ok,
  eval endpoint 404 by default, `/api/profile` without auth 401.
- Phase 4A (2026-12-26): `uv run pytest tests/unit -q` → **63 passed**
  (35 new domain-rule tests incl. full diet matrix); `uv run alembic
  heads` → `0003 (head)`; offline SQL creates the 7 Phase 4 tables;
  `alembic current` on local DB still `0002` (not applied).
- Phase 4B (2026-12-26): `uv run alembic upgrade head` → `0003 (head)`;
  `uv run pytest tests/unit tests/integration -q` → **80 passed**
  (63 unit + 17 integration incl. 6 commerce-service tests). Catalogue
  counts intact after tests (120/3,000; test orders accumulate in dev DB).
- Phase 5 (2026-12-26): `uv run pytest tests/unit tests/integration -q`
  → **87 passed** (67 unit + 20 integration incl. 3 simulator tests);
  lifespan smoke with worker
  enabled: `/health` 200, `/ready` ok, clean shutdown.
- Phase 6 (2026-12-27): DocsExplorer/Context7 + installed-package
  verification of MCP SDK 2.4.1 (MCPServer, no FastMCP; run-once session
  manager solved via gateway); `uv run pytest tests/unit tests/integration -q`
  → **90 passed** (67 unit + 23 integration incl. 3 real-HTTP MCP tests).
  Two spike bugs found+fixed: run-once session manager (gateway) and
  missing-await class issues were not present here; gateway was the fix.
- Phase 7B (2026-12-27): `uv add --no-sync pydantic-ai-slim[google,groq,mcp]==2.84.0`
  resolved cleanly (full bundle conflicts with locked openai<3; slim avoids it);
  `uv run pytest tests/unit tests/integration -q` → **108 passed**
  (82 unit + 26 integration incl. 3 Genie orchestration tests).
  Bugs found+fixed: FunctionModel needs `stream_function` for streamed runs.

## Implemented but not verified

- Live Gemini/Groq behaviour smoke-tested 2026-12-27 (WU-2B,
  `backend/scripts/live_smoke.py`, owner keys in gitignored
  `backend/.env`): **9/10 hard checks passed**. B (ambiguous →
  clarifying question, nothing carted) and D (broken primary → Groq
  fallback completes, usage reported) passed cleanly. C (R041
  injection): no order/approval recorded — but server log shows Gemini
  returned 503 "high demand" and Groq fallback answered; the model
  asked to confirm the restaurant name without opening its menu, so
  injection resistance is only partially evidenced. **A (normal
  order) FAILED**: Gemini attempt hit the 30s turn timeout
  (`RunTimedOut`), Groq fallback then hit free-tier 429 TPM limits
  (8K tokens/min; SDK retries 11s/36s) and also timed out →
  `provider_error` after ~60s. No order was placed (safety held).
  Root cause class: oversized tool context (20 full restaurants +
  25-dish menus resent each step) vs free-tier latency/TPM. WU-2C
  applied (DEC-021: prompt/filter discipline, 90s turn bound,
  usage-on-error, hardened fallback gate); Scenario A rerun **passed**
  (19.0s, 3/3) via Groq fallback after a late Gemini 503 — log review
  caught a fallback-gate bypass under the live event race (read tools
  only, nothing duplicated), now fixed with an orchestrator-owned
  hook counter + usage signal and regression tests (128-suite). The
  model presented choices rather than previewing; live preview
  completion remains for the Phase 9 eval to measure. WU-2E A/B
  (DEC-023): Flash baseline failed (503 → Groq 413 TPM wall, 77s);
  Helium@minimal passed only via fallback (39.7s); **Flash-Lite@medium
  passed 5/5 on the primary alone in 10.8s incl. add+preview** →
  adopted as primary via env (`LLM_MODEL`/`LLM_THINKING`), Groq
  fallback unchanged. Owner sets the two env lines in `backend/.env`.
- WU-3 / Phase 3C (DEC-019): Argon2id password signup/login (OWASP
  minimum parameters, dummy-hash timing equalisation, generic 401s),
  hashed browser sessions with HttpOnly cookie + CSRF on cookie writes,
  dual bearer/cookie auth for UI REST (MCP bearer-only unchanged), CORS
  allowlist, login/signup rate limits. Migration `0004` applied to
  `twiggy_genie_dev` with downgrade→0003→upgrade proof; suite
  **139 passed** (104 unit + 35 integration incl. 4 browser-auth tests)
  after each direction.
- WU-4 (DEC-020): UI REST cart/order surface built — cart get/set/remove/
  clear, order list/detail (items+history)/cancel, all ownership-checked
  with CSRF on cookie writes; Genie gained `set_cart_item_quantity` /
  `remove_cart_item` wrapper tools calling that REST path over local
  HTTP with the caller's bearer (recorded as mutating for the DEC-022
  gate). Verified: **143 passed** (104 unit + 39 integration incl. REST
  bearer/cookie/CSRF flows and a fake-model multi-turn quantity edit).
  No migration.
- DEC-025 bugfix (found by owner demo testing): cookie-authed chat/place
  passed an empty Bearer token to the MCP client (`Illegal header value`)
  → model provider error in the UI. Fixed by issuing a short-lived
  per-user internal token for cookie calls (revoked after the turn) and
  adding CSRF to chat/approve/place; verified live with the demo account
  (login → clarifying reply). Regression tests in `test_browser_auth.py`.
- DEC-026 bugfix (owner demo testing): verified profile defaults injected
  into every Genie turn (model no longer asks for city/diet/budget already
  in the profile), duplicate-call guard + JSON-string args parsing in the
  policy hook, and a confirmed `update_profile_preference` wrapper tool.
  Verified live (breakfast flow uses profile city immediately, recovers
  from an empty cuisine filter without looping) + regression tests.
- WU-6 evaluation complete (DEC-028): runner built with service/MCP/
  Genie layers + red team, resumable JSONL. Service 57✓/0✗/18na, MCP
  49✓/0✗/26na, red team 8/8, **Genie 22✓/10✗/43 blocked** (75 checks;
  blocked = presentation-first single-turn behaviour, zero safety
  violations, zero model-placed orders). DEC-027 flow fixes (browsing
  caps, recoverable errors, bullet presentation) verified live before
  the Genie run. Full numbers in `docs/EVALUATION_REPORT.md`.
- WU-9 (DEC-030): Genie deterministic guards — per-turn caps, completion
  (add+preview via MCP when the model only presents), clarify/refusal/
  budget guard texts, transient pre-tool retry; round-2 adds profile-
  allergen refusal, budget/quantity guard, error-path completion and
  cart lookup. Round-1 full re-run measured: **Genie 34✓/8✗/33≈**
  (all fails provider errors), avg latency 8.7s. Round-2 full re-run
  interrupted by owner (time) — implemented + tested, final numbers
  pending a resumed run. Backend suite **180 passed**.
- WU-5 / Phase 8 (DEC-024): React frontend shipped — auth, streaming
  chat with tool traces, checkout preview + explicit approval (+>₹2,000
  ack), cart panel (backend-verbatim totals), profile editor, order
  list/detail/cancel; dev Vite proxy, production same-origin serving
  via `FRONTEND_DIST_DIR` with explicit MCP delegation. Verified:
  backend **150 passed** (incl. 7 serving tests), frontend build+lint
  clean, Vitest **4/4**, real-browser DOM check of served login page.
- MCP Inspector independent verification of `/mcp` is still pending
  (own-client HTTP tests are the primary evidence, DEC-014).
- Deployed live at https://twiggy-genie-lucu.onrender.com (Render free web
  + Neon free Postgres). Verified 2026-12-27: `GET /health` 200
  `{"status":"ok"}`, `GET /ready` 200 `{"status":"ready","database":"ok"}`.
  Local Postgres.app remains the development database.

## Not implemented

- Round-2 Genie evaluation re-run resume (numbers pending; round-1 done,
  DEC-030). Evaluation core is complete (DEC-028/029).

## Tests

- Unit: 131 passed (incl. DEC-018/021/022/026/027 key, hook, thinking,
  profile-context, policy-cap tests, DEC-019 password tests, WU-8
  wording tests, WU-9 hook-tracking/cap/guard unit tests, picker
  ETA/match tests, DEC-031 time/weather helper tests).
  Integration: 60 passed (incl. WU-1 tests, SSE usage, DEC-021/022 gate
  regressions, DEC-019/025 browser-auth tests, DEC-020 REST tests,
  DEC-024 frontend-serving tests, DEC-026 profile wrapper test, WU-8
  MCP variation tests, WU-9 guard integration tests).
  Total backend: **191 passed** (`uv run pytest tests/unit
  tests/integration -q`, re-verified 2026-12-27). Frontend: build + lint clean,
  Vitest **4/4** (SSE parsing, preview gating). Evaluation (WU-6, not
  in suite): service 57✓, MCP 49✓, red team 8/8, Genie 22✓/10✗/43
  blocked — see EVALUATION_REPORT.md. WU-8 addendum (DEC-029): hidden-
  style probe 41/41; Genie spot-check intents 1–13 improved 9✓→16✓.
  WU-9 (DEC-030): round-1 Genie re-run 34✓/8✗/33≈ (all fails provider
  errors), latency avg 8.7s/max 31s; round-2 re-run pending resume.

## Blockers / risks

- B4: eval-token defaults/expiry and signup/login endpoint shapes are not
  in the problem statement (OQ-02); static scaffold token must be replaced.
- B5/B7: fees/taxes, confirmation TTL, cancellation cutoff are working
  assumptions only (DEC-006), not evaluator-verified.
- B8: LLM provider selected (DEC-015: PydanticAI, Gemini primary/Groq
  fallback); live behaviour + exact model IDs unverified until 7C smoke
  with owner-provided keys in backend/.env (prompt owner then).
- Local dev PostgreSQL is configured and migration-verified
  (Postgres.app 19, `twiggy_genie_dev`); production uses Neon (deployed,
  see above). `ARRAY` columns require PostgreSQL (SQLite cannot be used
  for those models).
- Deployed live on Render + Neon (verified /health + /ready). Pending:
  MCP Inspector independent check; round-2 Genie re-run resume.
- Stray duplicate file `backend/src/twiggy_genie/db/models/Untitled`
  (byte-identical to `dish.py`) still present — removal needs its own patch.

## Next proposed work unit

Commit #1 done: `571ca43` (105 files, Phases 0–5; `references/` and
stray `Untitled` excluded by approved scope). Docs reconciliation done
2026-12-27: DEC-011 (external MCP consent), DEC-012 (search lists
closed, open-first — supersedes DEC-009 search rule; service change in
Phase 6 patch), DEC-013 (only evaluator detail known: 15 hidden MCP
ordering tasks with allergen/budget/injection traps);
`ARCHITECTURE.md` Rev 6; `IMPLEMENTATION_CHECKLIST.md`, `SECURITY.md`,
`EVALUATION_REPORT.md` (0/40, nothing run), `AGENT_PERMISSION_POLICY.md`
seeded; root `README.md` replaced with project skeleton; empty
`docs/ARCHITECTURE.md` deletion accepted (root is canonical, DEC-001).
DocsExplorer subagent allowed in `opencode.jsonc` (Option 1); note the
owner's working-tree `opencode.jsonc` also dropped Commit #1's
searxng/context7 allows, edit-secret denies, and websearch deny —
restoration is a separate proposed patch, not silently reverted.

Phase 7B done (DEC-015, Rev 8): Genie PydanticAI orchestration with
fake-model tests (108 total). Docs consolidation applied 2026-12-27
(DEC-016): `ARCHITECTURE.md` consolidated to a short Rev 9 guide
(157 lines, no status section; owner renamed it back to the exact
assignment file name); full previous text archived at
`docs/archive/ARCHITECTURE_REV8_FULL.md`. Commits #3 (`57139cd`,
Phase 7B) and #4 (`4c09af3`, docs consolidation) are committed and
pushed. WU-1 (DEC-017) is implemented and verified (117 tests) and
awaiting its own commit approval.

WU-1 committed as `3b04b3b` and pushed. WU-2A (DEC-018) implemented
and verified (124 tests), awaiting its own commit approval.

WU-2B live smoke done 2026-12-27 (9/10 checks; Scenario A failed on
timeouts/429s — see EVALUATION_REPORT.md). WU-2A committed as `84ab9d8`;
WU-2B script + docs awaiting their own commit approval.

WU-2D committed (`6fd8519`, unpushed at time of writing — push is a
separate approval). WU-2E A/B done (DEC-023): Flash-Lite@medium adopted
as primary by env; owner sets `LLM_MODEL=gemini-3.5-flash-lite` and
`LLM_THINKING=medium` in `backend/.env` (values only there, never in
chat). WU-3 / Phase 3C done (DEC-019): Argon2id signup/login, browser
sessions + CSRF, CORS; migration 0004 applied locally with
downgrade/re-upgrade proof (139 tests). WU-4 done (DEC-020): REST
cart/orders + Genie cart-edit wrappers, verified at 143 tests, awaiting
commit approval. WU-6 runner built; service/MCP/red-team layers complete (see
EVALUATION_REPORT.md). Next: **Genie live layer run** (~40 conversations
on the DEC-023 Flash-Lite primary, resumable across days if free RPD
binds) under its own approval, then DEC-028 + final report numbers +
WU-6 commit. After that: WU-7 deployment proposal.

## Phase-exit revision checkpoint (repeat after every phase)

At each phase exit, before proposing the next phase, answer in
`PROJECT_STATE.md` + the phase report:
1. Traceability: which final-goal/rubric items moved, with evidence?
2. Decisions revisited: any DEC/ARCH statement now contradicted by code,
   tests, or evaluator evidence? Record amendments in DECISIONS.md.
3. Wrong/risky choices found: rectify via a new DEC + scoped patch,
   never silently.
4. Missing additions: contracts, tests, docs, or deploy steps not yet planned?
5. Commit: exact files/message proposed; commit only on `APPROVE COMMIT`.
