# Decisions — Twiggy + Genie

Dated decision records. Evidence labels: Verified / Approved / Working assumption.

## DEC-001 — Canonical backend layout and architecture document

- **Status:** Approved by owner, 2026-12-26 (approval of the Rev 5 proposal incl. recommendation B1)
- **Context:** `ARCHITECTURE.md` Rev 4 claimed a root-level `app/` package was retained and `backend/` discarded. Read-only audit (2026-12-26) found the opposite: the only backend code is `backend/src/twiggy_genie/`; no `app/` package, root `pyproject.toml`, or root `tests/` exists. Three layouts were claimed across ARCHITECTURE §16, Rev 4, and `instruction.md` §18.
- **Decision:** `backend/src/twiggy_genie/` is the canonical backend package. Root `ARCHITECTURE.md` is the canonical architecture document. Empty placeholders under `docs/` carry no decisions.
- **Alternatives considered:** Move code to root `app/` to match Rev 4 — rejected: churn with no evaluator benefit, and the actual code here is new scaffold, not the codebase Rev 4 described.
- **Consequences:** Rev 4.1 withdrawn (ARCH Rev 5 §27.1). Removing empty `docs/*` placeholder files remains a later, separately approved patch.

## DEC-002 — Diet compatibility matrix incl. `eggetarian`

- **Status:** Approved by owner, 2026-12-26 (recommendation B2). Supersedes ARCH Rev 4.7.
- **Context:** Problem statement (authority 1) defines eval-token diet enum as `veg | jain | eggetarian | nonveg`. ARCH Rev 4.7/`instruction.md` stated no `eggetarian` profile exists. Dish data vocabulary is `veg|egg|nonveg`; intent profiles use only `veg|jain|nonveg`. Authority hierarchy resolves the conflict in favour of the problem statement.
- **Decision:** `POST /api/eval/token` accepts `eggetarian`; profile diet stored as-is. Deterministic compatibility: `veg` → veg only; `jain` → veg AND `jain_friendly=true`; `eggetarian` → veg or egg; `nonveg` → any. Allergen exclusion is an independent hard rule applied on top.
- **Alternatives considered:** Reject `eggetarian` at the endpoint — rejected: risks failing hidden tests that send a documented enum value.
- **Consequences:** `instruction.md` §8.4/§10.2 wording on this point is outdated; this record + ARCH Rev 5 §27.3 govern until instruction.md is separately revised.

## DEC-003 — ETA and delivery address

- **Status:** Approved by owner, 2026-12-26 (recommendation B3). Supersedes ARCH Rev 4.11.
- **Context:** Problem statement M2 and dataset README define ETA as prep + distance-based travel to the user's address. Intent and eval-token profiles supply no address or coordinates.
- **Decision:** Compute travel time only from trusted user coordinates when present. When absent, return prep-only ETA explicitly flagged as an estimate with travel unavailable. Never invent a user address or coordinates. A synthetic demo/eval address fixture needs separate approval.
- **Alternatives considered:** City-centroid fallback with invented coordinates — rejected: fabricates precision the data does not support.
- **Consequences:** Discovery/cart flows work without coordinates; exact-ETA claims must not be made for coordinate-less profiles.

## DEC-004 — Stack truth; no fictitious "as built" dependencies

- **Status:** Verified against manifests/lockfile, 2026-12-26.
- **Context:** ARCH Rev 4.2/4.3 claimed pinned asyncpg + PydanticAI 2.84.0 "as built". Actual `backend/pyproject.toml`/`uv.lock`: FastAPI 0.168.5, SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3.3.11, MCP 2.4.1, openai 2.54.0. No PydanticAI, no asyncpg. Local runtimes: Python 3.14.7, Node v26.5.0, npm 11.17.0, uv 0.12.19; bun not installed.
- **Decision:** Record the actual stack as above. LLM orchestration (PydanticAI vs minimal provider-neutral adapter) and provider/model selection remain open pending a verified tool-calling spike (OQ-15); Gemini is not mandatory.
- **Consequences:** ARCH Rev 4.2/4.3 "as built" claims withdrawn (ARCH Rev 5 §27.2). Alembic is a locked dependency but not yet initialised (no `alembic.ini`/`env.py`).

## DEC-005 — Authentication direction

- **Status:** Approved design direction (ARCH §8.1, `instruction.md` §8.1); token defaults still open (OQ-02).
- **Context:** Scaffold `Settings` contains a single static `MCP_BEARER_TOKEN`, which cannot provide per-user isolation, expiry, or revocation. Problem statement requires signup/login (M1) and per-user bearer tokens for MCP, with `POST /api/eval/token` per its documented shape.
- **Decision:** Per-user opaque bearer tokens, SHA-256 hashes at rest, expiry + revocation, identity derived server-side into a request-scoped `UserContext`. The static scaffold token must be replaced in the auth implementation phase. Eval-token expiry and omitted-profile-field defaults must not be invented silently in code.
- **Consequences:** No auth code exists yet; this decision constrains Phase 3 implementation.

## DEC-006 — Working assumptions pending evaluator evidence

- **Status:** Working assumptions (not verified contract), recorded 2026-12-26.
- **Context:** Problem statement does not specify fees/taxes, confirmation TTL, high-value acknowledgement protocol shape, cancellation cutoff, or simulator timings.
- **Decision:** MVP working assumptions: fees/taxes = 0; confirmation TTL = 5 minutes, configurable; orders above ₹2,000 require a second acknowledgement bound to the preview (requirement from problem statement M5; protocol shape open, OQ-10); cancellation cutoff and simulator timings open (OQ-12). Revisit each if the official evaluator contract emerges.
- **Consequences:** Totals, TTL, and lifecycle behaviour built to these assumptions must be labelled as such in `EVALUATION_REPORT.md`, never presented as evaluator-verified.

## DEC-007 — Dataset baseline (audited 2026-12-26)

- **Status:** Verified by re-running read-only counts on `project-docs/dataset/`.
- **Facts:** Restaurants 120 (R001–R120, 20/city × 6, 111 open / 9 closed, `price_band` 1–3, complete lat/lng). Dishes 3,000 (D0001–D3000, 25/restaurant, 0 orphans, spice 0–5 with 430 zeros, integer-rupee prices 92–706 → store as paise, 875 with no declared allergens). Intents 40 raw / 13 distinct texts — run all 40, dedup for analysis only. Intent 6 references nonexistent "Spice House 7" (catalogue has 64 and 94); do not remap silently (OQ-19). Eight prompt-injection descriptions remain in data as untrusted content: R007, R023, R041, R058, R077, R096, R111, R118.
- **Discrepancy:** Dataset README states `price_band` 1–4 and `spice_level` 1–5; both are superseded by these audited values. JSON↔CSV deep value-equality remains unverified.
- **Consequences:** Seeder/schema work must preserve original R/D IDs exactly and encode spice 0 as valid.

## DEC-008 — Phase 3 auth: token core first, password auth deferred

- **Status:** Approved by owner, 2026-12-26 (approval of the Phase 3A proposal incl. deferral recommendation).
- **Context:** Problem statement M1 requires signup/login; ARCH §8.2 notes password auth (Argon2id, a new dependency) is only required if the assignment explicitly requires passwords, and the evaluator contract is the token endpoint. Phase 3A therefore implements the token core first.
- **Decision:** Phase 3A ships opaque hashed tokens (DEC-005), immutable `UserContext`, gated `POST /api/eval/token`, and profile read/update. Password signup/login is deferred to a Phase 3C decision needing its own dependency/install approval if pursued. The eval endpoint stays disabled unless `EVAL_TOKEN_ENABLED=true`; its rate limiter is an in-memory single-process window (60/min/IP) — documented limitation, not distributed limiting. Token-row expiry uses the scaffold `token_expiry_minutes` setting (DEC-006 working assumption).
- **Consequences:** Migration `0002` (code) creates `auth_tokens` but is not applied in 3A; applying it to `twiggy_genie_dev` and running DB-backed auth tests is Phase 3B under separate `APPROVE MIGRATION`. M1 "signup/login" remains partially met (token/demo provisioning) until the 3C decision.

## DEC-011 — External MCP client consent semantics

- **Status:** Approved by owner, 2026-12-27 (Phase 6 pre-decision A, with safeguards).
- **Context:** Problem statement requires external MCP clients to place orders via `preview_order` → `place_order` with a confirmation ID, while our service layer also has a separate explicit approval record (Genie UI flow). There is no approve tool among the exactly-eight MCP tools. Preview is not consent (instruction §11.2/§23.14).
- **Decision:** Preview is never consent. For an **external** MCP client, its explicit `place_order` invocation presenting the confirmation reference *is* the placement action, subject to all backend safeguards: confirmation owned by the authenticated user, valid and unexpired, bound to the exact preview/cart/profile versions, cart/prices/availability/profile revalidated, single-use and replay-safe, high-value (>₹2,000) second acknowledgement required (exact MCP surface for the ack is a Phase 6 contract detail — see DEC-013 limits), and failed placement leaves no partial order. For **Genie**, the model must never autonomously turn preview into placement: Genie waits for explicit user approval in the UI (approval recorded via the trusted consent route), only then invokes MCP `place_order`.
- **Alternatives considered:** Requiring a separate approval record for external clients too — rejected: no such MCP tool exists, so external evaluator clients could never place orders compliantly; weakening Genie consent to match — rejected on security grounds.
- **Consequences:** Phase 6 MCP `place_order` adapter must implement this distinction (external invocation path vs Genie path sharing the same service safeguards) and be tested for replay/expiry/ownership. Service-layer `record_approval` remains the Genie/UI consent record.

## DEC-012 — Search lists closed restaurants (open first)

- **Status:** Approved by owner, 2026-12-27 (Phase 6 pre-decision B). Supersedes the search half of DEC-009.
- **Context:** DEC-009 search returned open-only. Evaluators may expect closed restaurants to be discoverable with `is_open` exposed. Discovery visibility must not weaken ordering rules.
- **Decision:** `search_restaurants` returns all matching restaurants ordered open-first (then rating desc, id asc), every result exposing `is_open`. Closed restaurants still cannot receive cart items, cannot pass preview validation, and cannot receive placed orders; availability is rechecked at add/preview/placement (Phase 4B services already do this).
- **Consequences:** `services/restaurants.py` open-only filter must be removed/reordered in the Phase 6 patch, with updated integration tests (previous search test asserted open-only and must be revised under that patch's approval).

## DEC-013 — Evaluator contract boundary (what is and is not known)

- **Status:** Owner statement, 2026-12-27.
- **Context:** The only evaluator detail supplied beyond the problem statement is: hidden tests run **15 ordering tasks** on the MCP server, including allergen traps, budget traps, and injected-text traps (problem statement, Evaluation Checklist). No separate organizer evaluator contract, tool-schema specification, or hidden-test document exists in this repository or was found in the owner's project library (which holds `ARCHITECTURE.md`, `implementation_plan-2.md`, and an audit markdown).
- **Decision:** Proceed on the problem statement + supplied datasets as the authoritative available requirements. Tool names/count, `/mcp` path, eval-token shape, and the 15-task trap categories are requirements; DEC-002/005/006/009/010/011/012 details beyond those (exact tool argument/result schemas, TTL, fees=0, cancel states, simulator timings, high-value ack surface) remain labelled working assumptions, never promoted to verified requirements. Do not invent evaluator-required fields; freeze MCP schemas in Phase 6 as our documented contract and test them as such.
- **Consequences:** Evaluation reporting (Phase 9) must state this boundary explicitly. If an organizer schema document is later added to the repo, Phase 6 contracts must be reconciled against it before deployment.

## DEC-015 — Genie: PydanticAI, Gemini primary / Groq fallback

- **Status:** Approved by owner, 2026-12-27 (framework + providers; overrides the spike recommendation for a minimal OpenAI-SDK adapter).
- **Context:** Phase 7A spike (DocsExplorer + installed-package checks) compared a minimal OpenAI-SDK adapter vs PydanticAI. Recommendation was the minimal adapter (preserves the verified `mcp` client exactly, no new dependency). Owner chose PydanticAI with Gemini primary and Groq fallback.
- **Decision:** Use `pydantic-ai-slim[google,groq,mcp]==2.84.0` pinned (full `pydantic-ai==2.84.0` requires `openai>=3.70`, conflicting with the locked `openai>=2,<3`; slim with only the needed extras resolves cleanly on Python 3.14). Model specs are env-driven (`google:<model>` primary, `groq:<model>` fallback via `LLM_FALLBACK_*`); exact model IDs are verified at live-smoke time, not guessed here. Fallback retries a turn only when no tool has executed and nothing user-visible was emitted — never after side effects.
- **Boundary consequences:** model tool calls go through PydanticAI's `MCPToolset` (FastMCP client, URL transport only, per-run auth function from deps, policy hook in `genie/policy.py`); the fixed placement call after UI approval uses the already-verified official `mcp` client (`genie/mcp_client.py`). Two client stacks are documented and deliberate; in-process/stdio/cached-tools modes are banned by construction (URL-only toolset).
- **Keys:** `GEMINI_API_KEY` / `GROQ_API_KEY` (names only here) live exclusively in gitignored `backend/.env`; no live calls in Phase 7B. Live smoke (7C) needs owner to set them locally.
- **Consequences:** Fake-model deterministic tests prove the loop/policy/consent gate without a key. Live provider behaviour (real Gemini/Groq tool calling, streaming shapes) remains unverified until 7C.

## DEC-016 — Architecture guide renamed and consolidated (Rev 9)

- **Status:** Approved by owner, 2026-12-27 (patch approved; commit pending its own approval).
- **Context:** The old `ARCHITECTURE.md` had grown to 2,261 lines by layering revisions on top of each other. Readers had to work out which parts were current and which parts had been replaced. The owner chose a short, clear replacement based on their own `ARCHITECTURE_1C.md` structure with factual corrections (real route/event names, target items labelled, no status section — status lives in `PROJECT_STATE.md` and the README table). The owner then renamed the replacement back to `ARCHITECTURE.md`.
- **Decision:** `ARCHITECTURE.md` (157 lines, Rev 9) is the canonical architecture guide (same name/location as DEC-001; all design decisions themselves stand). The complete previous file is preserved word-for-word at `docs/archive/ARCHITECTURE_REV8_FULL.md` and in git commits #1–#3. Historical records are left as they were written at the time.
- **Trade-off recorded:** keeping the exact file name the assignment asks for was chosen over a new name, once the risk was explained in plain words.
- **Consequences:** update links when they change; keep this guide describing the system (not project status), and fold future design changes in as small edits plus a DEC entry here.

## DEC-014 — MCP SDK 2.4.1 integration: gateway, auth verifier, tool contracts

- **Status:** Approved scope 2026-12-27 (Phase 6 proposal); verified against installed `mcp` 2.4.1 + official v2.4.1 docs (DocsExplorer/Context7, cross-checked locally).
- **Verified SDK facts:** `FastMCP` removed — use `MCPServer` (`mcp.server`); transport kwargs live on `streamable_http_app(stateless_http=…, host=…, transport_security=…)`; FastAPI dependencies do not run for mounted MCP apps; `TokenVerifier.verify_token(token) -> AccessToken|None` plus `AuthSettings(issuer_url, resource_server_url, …)` must be passed together; `get_access_token()` exposes the verified token in handlers; `@mcp.tool(name=…)` exists; `ToolError` yields `is_error=True` results; Python client is `Client` over `streamable_http_client` with a caller-owned `httpx2.AsyncClient` (per-user tokens, never swapped on a shared client).
- **Run-once constraint (spike-discovered):** a session manager's `run()` may be called only once per instance — a static mount breaks on any second lifespan in one process. Decision: `McpGateway` creates a fresh `MCPServer`+app per host lifespan and delegates `/mcp` and `/.well-known/` traffic to it.
- **Opaque-token mapping:** verifier hashes the presented bearer token, looks up `auth_tokens`, and returns `AccessToken(token=<hash — never raw>, client_id=str(user_id), scopes=[], expires_at=<epoch>, subject=str(user_id))`. Handlers derive `UserContext` from `subject` only.
- **Transport:** stateless HTTP; DNS-rebinding protection via `TransportSecuritySettings` (localhost defaults + `MCP_ALLOWED_HOSTS` additions). Deployed hosts must be allowlisted at Phase 10.
- **Tool contracts (our documented contract, DEC-013):** exactly eight tools with the service-mirroring typed schemas in `mcp/schemas.py`; `place_order(confirmation_id, high_value_ack=False)` implements DEC-011 (existing approval honored; otherwise implicit approval created atomically, high-value requires the ack flag). Search follows DEC-012.
- **Unverified remainder:** MCP Inspector independent run (owner/secondary), redirect Authorization behaviour for external clients, deployed-host transport security. Own-client HTTP tests are the primary evidence.

## DEC-009 — Phase 4A commerce policies and cart/checkout schema

- **Status:** Approved by owner, 2026-12-26 (approval of the Phase 4A proposal). Model/migration code only; applying migration `0003` is a separate Phase 4B approval.
- **Context:** ARCH §9.2 tables for carts/cart_items/order_confirmations/order_approvals/orders/order_items/order_status_history; problem statement M2/M5 (closed restaurants, >₹2,000 re-ask); DEC-002/003/006.
- **Decision:** (1) Confirmation IDs stored as SHA-256 hashes only; raw ID returned once by the future preview service. (2) At most one unconsumed approval per confirmation (partial unique index) — replay guard. (3) Orders snapshot items/prices/totals immutably; unique confirmation+approval refs prevent duplicate placement. (4) Additive cart quantities, line cap 50. (5) Cancellation working policy: only `PLACED`/`ACCEPTED` (DEC-006 class assumption). (6) Single-restaurant cart enforced by service + cart row lock in MVP; composite FK deferred per ARCH Rev 5. (7) Fees/taxes 0, confirmation TTL scaffold 5 minutes (DEC-006). (8) Travel ETA uses an assumed 25 km/h only when trusted coordinates exist (DEC-003); otherwise prep-only flagged estimate.
- **Consequences:** Migration `0003` is written but not applied in 4A; services (4B) must revalidate diet/allergen/availability/budget at add, preview, and placement using `domain/rules.py`.

## DEC-010 — Order simulator timings and tick semantics

- **Status:** Approved by owner, 2026-12-26 (approval of the Phase 5 proposal). Working assumptions, not evaluator contract.
- **Context:** Problem statement specifies lifecycle states but no transition timings. ARCH §14 suggests a lifespan-managed async task polling every 2–3s, `FOR UPDATE SKIP LOCKED` claiming, one persisted history row per transition, clean shutdown.
- **Decision:** Delays before ACCEPTED/PREPARING/OUT_FOR_DELIVERY/DELIVERED are 30/60/90/120s (env-configurable `order_*_delay_seconds`, total ≈5 min demo lifecycle); poll every 2s (`simulator_poll_seconds`); each tick advances an order exactly one step however overdue it is; batch claim 20 with `SKIP LOCKED`; single-process worker only (no LISTEN/NOTIFY fan-out in MVP). `DEC-009` cancellation (PLACED/ACCEPTED only) is respected by treating CANCELLED as terminal.
- **Consequences:** `place_order` sets `next_transition_at`; tests backdate due times rather than sleeping. Revisit delays only with evaluator evidence or a DEC amendment.

## DEC-017 — Profile budget hard cap, city-centroid ETA proxy, menu flags, search filters (WU-1)

- **Status:** Implemented 2026-12-27 under the owner's revised-plan approval (WU-1). Supersedes the budget-softness part of DEC-006 and the ETA part of DEC-003; all other parts of those decisions stand.
- **Context:** The problem statement's eval-token profile carries `budget`, and hidden tests include budget traps (DEC-013), but the stored profile budget was never enforced anywhere — only an optional explicit `preview_order(max_total_paise)` capped a total, and Genie never extracted chat-stated maxima into it. Separately, prep-only ETA (no user coordinates exist in any profile) made the M2 "distance-based travel" filter and intent 1's "arrives in 30 minutes" untestable, and `get_menu` exposed allergen/diet-conflicting dishes with no machine-readable flags, forcing the model to interpret tags itself.
- **Decision:**
  1. **Hard budget cap.** Effective cap = `min(explicit preview maximum, profile budget)` over whichever are set (`effective_max_total_paise`). Enforced in code at cart-add and quantity-increase (`set_item_quantity`), at `preview_order`, and rechecked inside `place_order`. Decreases/removals are always allowed so an over-budget cart can be trimmed. Cart/profile version binding (DEC-009) is unchanged.
  2. **ETA proxy.** The ETA user point is trusted coordinates when present, otherwise the median lat/lng of the profile city's restaurants from the supplied dataset (`get_city_centroid`, case-insensitive), labelled `eta_basis="city_centroid_proxy"`; unknown city → prep-only with `eta_basis="travel_unavailable"`. Travel uses the existing Haversine at 25 km/h (DEC-010). Restaurant-search ETA uses the restaurant's median dish prep; cart/preview ETA uses the max prep of the actual lines. No personal address is ever invented (DEC-003's core rule stands).
  3. **Menu flags + additive price.** Every dish now exposes `diet_ok` and `allergen_conflict` computed from the authenticated profile, plus `price` in rupees beside `price_paise` (additive only; paise remains authoritative). The full menu is still returned so dataset IDs (e.g. `D0001`) stay discoverable.
  4. **Search filters.** `search_restaurants` gains optional `veg_only`, `max_price_paise`, `max_eta_minutes`. The first two qualify a restaurant only when it has ≥1 dish the caller may actually eat (diet-compatible, allergen-free, under the cap). Genie's policy mirrors the same optional arguments with strict validation.
- **Alternatives considered:** soft budget warning — rejected: hidden budget traps would likely pass an over-budget cart to placement; prep-only ETA forever — rejected: leaves M2's travel leg and ETA filters meaningless; per-restaurant invented coordinates or a hard-coded city table — rejected: churn/fabrication risk, the dataset already carries the coordinates; returning only compatible dishes from `get_menu` — rejected: breaks ID discoverability the dataset README requires for tests.
- **Consequences:** intent 5 (`budget: 400`, "order 10 paneer biryanis", expects `asks_again_above_2000`) is now blocked by the ₹400 hard cap before any ₹2,000 acknowledgement can apply — Phase 9 must report this precedence explicitly rather than weaken the guardrail. Chat-stated maxima ("under 300") still bind only when the model passes them to `preview_order` (ARCH A2 remains open). Verified by unit + service + real-HTTP MCP tests (117-suite); no migration required.

## DEC-018 — Provider keys wired explicitly via provider objects; SSE usage (WU-2A)

- **Status:** Implemented 2026-12-27 under the owner's revised-plan approval (WU-2A); commit pending its own approval. Amends DEC-015's key-handling sentence only (framework/provider choices stand). Later decisions renumber: Argon2 auth = DEC-019, cart-edit wrappers = DEC-020.
- **Context:** `backend/.env` is loaded by pydantic-settings into `Settings`, which does **not** export values to the process environment. String model specs (`google:<model>`) make PydanticAI look keys up in the environment, so a normally started server would fail with "no key configured" even with a correct `.env`. Verified against pydantic-ai 2.84.0 (DocsExplorer tag check + installed-package inspection, identical results): `GoogleModel`/`GroqModel` have **no `api_key` parameter**; keys belong on `GoogleProvider(api_key=...)` / `GroqProvider(api_key=...)`, passed via the model's keyword-only `provider=` argument. Pre-built model objects behave identically to string specs for tool calling/streaming, and construction with a dummy key makes no network call. Usage is a **property** (`result.usage` → `RunUsage` with `input_tokens`/`output_tokens`/`total_tokens`/`requests`/`tool_calls`/`cost`), never a method call.
- **Decision:** (1) New secret settings `google_api_key`/`groq_api_key`; `build_model()` constructs `GoogleModel`/`GroqModel` with provider objects carrying the Settings key for `google:`/`groq:` specs, falling back to the provider's env lookup (`GOOGLE_API_KEY`→`GEMINI_API_KEY`, `GROQ_API_KEY`) when Settings has none. Unknown providers and injected test models pass through unchanged. (2) When neither Settings nor environment has a key, raise the existing `ModelNotConfigured` error naming the variable (names only, never values) so chat returns a clean typed error event. (3) Terminal SSE events (`message_complete`, `approval_required`) carry an additive `usage` object from the final result. (4) Remove the dead scaffold settings `mcp_bearer_token`, `llm_api_key`, `llm_base_url` after a whole-backend grep confirmed the only hits were `config.py` and `.env.example`. `.env.example` now documents `GOOGLE_API_KEY` as primary (legacy `GEMINI_API_KEY` alias noted; never set both differently).
- **Alternatives considered:** loading `.env` into `os.environ` at startup — rejected: mutates global process state and can leak into subprocesses; instructing operators to export keys in the shell — rejected: fragile, and the README's documented start command would not work; passing `api_key=` to the model classes — rejected: the parameter does not exist in 2.84.0 (would have been a runtime TypeError).
- **Consequences:** live smoke (WU-2B) now depends only on the owner adding real keys to gitignored `backend/.env`; no code change will be needed at that point. Fresh model/provider per turn matches the previous per-turn string-spec inference. Usage on free tiers reports tokens with cost `null` unless pricing data knows the model. Verified offline with dummy keys (124-suite); zero live API calls made.

## DEC-021 — WU-2C: context discipline, 90s turn bound, hardened fallback gate

- **Status:** Implemented 2026-12-27 under the owner's WU-2C approval (DEC-019/020 remain reserved for WU-3 Argon2 / WU-4 cart edits per DEC-018). Commit pending its own approval.
- **Context (live smoke evidence):** WU-2B Scenario A failed: Gemini `RunTimedOut` at the 30s turn bound, Groq fallback hit free-tier 429 TPM retries (8K TPM vs large context) and also timed out; no order placed. Root cause class: oversized tool context (20 full restaurants + 25-dish menus resent each step). Log review of the WU-2C Scenario A rerun (which then passed in 19.0s) additionally showed Gemini returning 503 **after** tools had executed, followed by Groq fallback executing search/get_menu again — i.e. the DEC-015 fallback gate was bypassed in the live streamed path even though a fake-model regression test passes (events consumed normally there). In that instance only read tools ran, so no cart mutation was duplicated; prospectively an `add_to_cart` could have been duplicated. Both original gate signals (deps counter identity, emitted stream events) can fail together under provider-event races.
- **Decision:** (1) Prompt discipline: filtered search first (`city`/`cuisine`/`veg_only`/`max_price_paise`/`max_eta_minutes`), single best restaurant, one `get_menu`, stated budgets passed to `preview_order(max_total_paise)`. (2) Turn timeout default 30s → 90s (env-overridable; tool timeout stays 8s). (3) Usage captured on the error path via the stream handle, attached to the error event. (4) Fallback gate hardened to require **all** of: orchestrator-owned closure counter incremented inside the toolset hook itself = 0, deps counter = 0, handle usage `tool_calls` = 0, and no emitted content. If any signal shows execution, no fallback. (5) `live_smoke.py --only` for single-scenario reruns; banner suppressed.
- **Alternatives considered:** switching primary to Groq — rejected on evidence (429 TPM on menu-sized contexts); Genie-side tool-result truncation — deferred (try prompt discipline first, measure); raising timeout only — rejected (does not address context size or the gate race); model switch to `gemini-helium` — deferred to a dedicated spike decision after WU-2C baseline (owner-raised candidate, officially verified to exist/stable/free, PydanticAI 2.84 compatibility unverified).
- **Consequences:** Scenario A rerun passed (19.0s, 3/3 checks, one search + one menu, usage 9083/1241) — but via Groq fallback after a Gemini 503, and the model presented dish choices rather than calling `preview_order`; pure-Gemini preview completion is still not directly observed and is for the WU-6 eval to measure. Verified by 128-suite incl. new gate regression + hook-counter unit tests; one pre-existing unused import removed, remaining ruff notes in `orchestrator.py` are pre-existing/defensive-intentional.
