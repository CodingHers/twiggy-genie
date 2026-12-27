# Implementation Checklist — Twiggy + Genie

Status key: Done (verified) / In progress / Pending / Blocked-decision.
Evidence for Done items lives in `docs/PROJECT_STATE.md` (commands + results).

## Phase 0 — Audit & architecture reconciliation
- [x] Read-only audit (repo, datasets, manifests, git, versions) — Done 2026-12-26
- [x] Architecture Rev 5 reconciliation (canonical layout/stack truth) — Done, DEC-001…007
- [x] Architecture Rev 6 (Phase 6 pre-decisions DEC-011…013) — Done 2026-12-27

## Phase 1 — Foundation
- [x] 1A: config, lazy DB session, model registration, Alembic scaffolding, migration 0001 code, logging/redaction, health/readiness, unit tests — Done
- [x] 1B: local `twiggy_genie_dev` created, `0001` applied (later superseded by 0002/0003), integration test — Done

## Phase 2 — Catalogue data
- [x] 2A: dataset validator + idempotent seeder code, dry-run verified — Done
- [x] 2B: seeded local DB (120 restaurants / 3,000 dishes, IDs preserved, rerun no-op) — Done

## Phase 3 — Auth & profiles
- [x] 3A: auth_tokens model + migration 0002 code, hashed opaque tokens, `UserContext`, gated eval-token endpoint, profile read/update, unit tests — Done (code)
- [x] 3B: migration 0002 applied locally, DB-backed auth/security tests, downgrade/re-upgrade proof — Done
- [x] 3C: password signup/login + browser session/CSRF (DEC-019, WU-3) — Done: Argon2id, hashed sessions, CSRF on cookie writes, CORS allowlist; migration 0004 applied locally

## Phase 4 — Commerce services
- [x] 4A: cart/confirmation/approval/order models, domain rules, migration 0003 code, DEC-009 — Done (code)
- [x] 4B: migration 0003 applied locally; search/menu/cart/preview/approval/place/track/cancel services + integration tests — Done

## Phase 5 — Order simulator
- [x] State machine, lifespan worker (SKIP LOCKED, one step/tick), DEC-010 timings, unit+integration tests — Done

## Phase 6 — MCP server
- [x] 6.0 Verify installed MCP SDK 2.4.1 APIs + official docs (DocsExplorer/Context7 + local installed-package cross-check; MCPServer/gateway constraints found) — Done 2026-12-27
- [x] 6.1 Resolve MCP auth boundary: per-user bearer → `UserContext` inside MCP handlers (`DbTokenVerifier`, subject mapping) — Done, DEC-014
- [x] 6.2 Freeze eight tool contracts (typed schemas in `mcp/schemas.py`; our documented Phase 6 contract per DEC-013) — Done
- [x] 6.3 Change search service to DEC-012 (all matching, open first, `is_open` exposed) + revised tests — Done
- [x] 6.4 Implement `/mcp` Streamable HTTP server (`McpGateway`, stateless); adapters dispatch to shared services only — Done
- [x] 6.5 External-client consent semantics per DEC-011 (`place_order` implicit approval + `high_value_ack` flag) — Done
- [x] 6.6 Automated tests: own Python MCP client over real HTTP (discovery=exactly 8, auth, ownership, traps, replay, high-value, cancel) — Done, suite 90 passed
- [ ] 6.7 Independent verification with MCP Inspector against running `/mcp` — Pending owner-run secondary check (record result in PROJECT_STATE when run)
- [ ] 6.8 Phase-exit revision checkpoint + `APPROVE COMMIT` proposal (Commit #2) — Checkpoint in Phase 6 report/project state; commit on owner approval

## Phase 7 — Genie agent
- [x] Provider/orchestration spike — Done; owner chose PydanticAI, Gemini primary / Groq fallback (DEC-015)
- [x] Genuine HTTP MCP client in Genie; user-token propagation; no service bypass — Done (toolset + fixed place call)
- [x] Bounded orchestration, allowlist/strict validation, preview→UI-approval gate (model never auto-places) — Done (fake-model verified)
- [x] Typed SSE events; fake-provider deterministic tests — Done (108 suite)
- [ ] Small real-provider live smoke (Phase 7C) — Pending owner keys in backend/.env + exact model IDs verified then

## Phase 8 — React frontend
- [x] Chat/SSE, tool trace, cart panel, profile, preview + explicit consent, high-value ack, tracking/cancel (DEC-024; restaurant/menu results render inside chat via tool traces)
- [x] Browser auth strategy (cookie/CSRF) per Phase 3C (DEC-019); no client-side authoritative calculations
- [x] Frontend tests/build — Vitest 4/4, `npm run build` + lint clean, browser DOM check of served page

## Phase 9 — Evaluation & security hardening
- [x] Eval runner: all 40 raw intents (service + MCP + Genie layers reported separately), intent-6 anomaly preserved (DEC-028)
- [x] Red-team suite: 8 injection records, allergen/budget traps, replay, spoofing, cross-user probing — 8/8 pass
- [x] `EVALUATION_REPORT.md` + `SECURITY.md` finalised from observed results only

## Phase 10 — Deployment & submission
- [ ] Neon (or verified hosted Postgres) + app hosting chosen by verified SSE/MCP support; separate `APPROVE DEPLOY`
- [ ] Migrations/seed on hosted DB under separate migration/seed approvals (direct endpoint for migrations)
- [ ] Live verification: health, auth, REST, SSE, `/mcp` via independent client; persistence across restart
- [ ] Public GitHub repo (separate `APPROVE PUSH`), README/demo final, commit SHA recorded in eval report

## Post-7B correction units (revised plan, 2026-12-27)

- [x] WU-1: DEC-017 hard budget cap (add/preview/place), city-centroid
  ETA proxy, dish `diet_ok`/`allergen_conflict`/`price` flags, search
  `veg_only`/`max_price_paise`/`max_eta_minutes` filters — Done + verified
  (117 tests; commit pending its own approval)
- [x] WU-2A: explicit provider API keys in settings, remove dead scaffold
  settings, SSE usage capture (DEC-018) — Done + verified (124 tests;
  commit pending its own approval)
- [x] WU-2B: live Gemini/Groq smoke (owner keys in backend/.env) — Done:
  9/10 checks passed; Scenario A failed (30s timeout + Groq 429 TPM on
  large context, no order placed). See EVALUATION_REPORT.md. WU-2C fix
  proposed next; script + docs commit pending its own approval
- [x] WU-2C: prompt/filter discipline, 90s turn timeout, usage-on-error,
  hardened fallback gate (DEC-021) — Done: Scenario A rerun PASS (19.0s,
  via Groq fallback after late Gemini 503; gate bypass found in log
  review and fixed). Commit pending its own approval
- [x] WU-2D: fast failover — per-attempt budgets, first-event deadline,
  read-only-aware gate, LLM_THINKING passthrough (DEC-022) — Done +
  verified (131 tests; commit pending its own approval). Live model
  A/B follows under separate approval
- [x] WU-2E: live model A/B on Scenario A (DEC-023) — Flash-Lite@medium
  adopted as primary (10.8s, 5/5, primary alone); Helium@minimal and
  Flash baseline failed the adopt rule. Owner env switch pending
- [x] WU-3: Argon2 password signup/login + browser session/CSRF/CORS
  (DEC-019) — Done: migration 0004 applied locally (downgrade/re-upgrade
  proven), 139 tests pass. Commit pending its own approval
- [x] WU-4: REST cart/order reads + Genie cart-edit wrappers, real
  multi-turn via client history + `view_cart` (DEC-020) — Done +
  verified (143 tests; commit pending its own approval)
- [x] WU-5: React frontend (replace Vite template; Vitest install approval;
  same-origin static serving) (DEC-024) — Done + verified (backend 150,
  Vitest 4/4, build/lint clean, browser check). Commit pending approval
- [x] WU-6: 40-intent eval runner (3 layers, resumable) + red team
  (DEC-028) — Done: service 57✓/0✗, MCP 49✓/0✗, Genie 22✓/10✗/43
  blocked, red team 8/8. Commit pending its own approval
- [x] WU-8: final contract variations (case/alias/budget formats,
  full search, strict veg_only, quantity default), Genie act-or-ask
  prompt + never-empty guard, plain-language errors, signup address,
  docs accuracy (DEC-029) — Done: probe 41/41, backend 170 passed,
  Genie spot-check (1–13) 9✓→16✓. Commit pending its own approval
- [x] WU-9: Genie deterministic guards (per-turn caps, MCP completion,
  clarify/refusal/budget texts, transient retry; round-2 profile/
  budget/error-path guards) (DEC-030) — Done: suite 180 passed;
  round-1 Genie re-run 34✓/8✗/33≈ (all fails provider errors);
  round-2 re-run interrupted (owner time), resume pending. Commit
  pending its own approval
- [x] Phase 10 prep: Dockerfile (single container, frontend+backend),
  .dockerignore, production env template in .env.example — Done and
  verified locally 2026-12-27: image builds; disposable-Postgres smoke
  ran migrations to 0004, seeded 120/3,000, /ready ok, MCP unauth 401.
  Host/DB provisioning pending separate approvals
- [ ] WU-7: deployment (Docker, hosted DB, deploy env incl.
  `EVAL_TOKEN_ENABLED=true`, live verification) — Pending

## Standing rules
- Commit after every phase, only on `APPROVE COMMIT: <exact message + files>` after status/diff review. Commit #1 = `571ca43` (Phases 0–5).
- Revision checkpoint at every phase exit (template in `PROJECT_STATE.md`).
- Never proceed to a phase on “next” alone — proposal first, explicit approval, then build.
