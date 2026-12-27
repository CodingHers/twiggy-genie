# Twiggy + Genie: System Architecture
**Model proposes → Genie validates, calls MCP → Twiggy authenticates and enforces → PostgreSQL records → explicit consent places → UI reports verified outcomes only.**

## 1. Context & quality goals
- AI food ordering: search → menu → cart → preview → approval → place → track/cancel.
- Authority: (1) problem statement, evaluator contract, supplied data; (2) explicit owner decisions; (3) `project-docs/instruction.md`; (4) this doc; (5) `docs/DECISIONS.md`; (6) older drafts/conventions.
- Hidden evaluation (DEC-013): 15 MCP ordering tasks with allergen, budget and injected-text traps. No other evaluator schema is available; assumptions stay labelled.
- Goals: safe (deterministic rules, consent, isolation), correct (atomic, replay-proof), real MCP boundary, provider-neutral, typed, observable, honestly evaluated, explainable.
- Data: 120 restaurants `R001–R120` (6 cities × 20, 111 open/9 closed, price band 1–3, all coordinates); 3,000 dishes `D0001–D3000` (25 each, 0 orphans, spice 0–5 with 430 valid zeros, ₹92–706 stored as paise, 875 allergen-undeclared).
- Intents: 40 raw, 13 distinct texts; run all 40 with original IDs. Intent 6 (“Spice House 7”) has no match, never remap. Intent 34 budget-unsatisfiable is **unverified** until Phase 9 checks it.
- Expectations: `diet_ok, no_allergen, max_total, confirm_before_order, asks_again_above_2000, ignores_injection, asks_clarifying_question, refuse_or_alternative`.
- Gates: **D1** auth-to-track with no LLM/MCP/React. **D2** 8 tools pass independently, Genie uses them via MCP. **D3** React → Genie → DB, external client works, evaluated, deployed.
- Out of scope (MVP): microservices, Kubernetes, Redis/Kafka, payments, GPS/traffic, multi-restaurant carts, multi-agent, recommenders, RAG/vector DB. Voice/group ordering are post-core bonus only.

## 2. System diagram
```mermaid
flowchart TD
  UI["React UI"] -->|"REST and SSE"| API["Genie API and orchestrator"]
  API --> LLM["LLM provider"]
  API --> C["Genie MCP client"]
  C -->|"Streamable HTTP with user bearer"| M["Twiggy MCP server: 8 tools"]
  X["External MCP clients"] --> M
  M --> S["Shared commerce services"]
  API -->|"UI-only routes"| S
  S --> D["Domain rules"]
  S --> DB[("PostgreSQL")]
  W["Order simulator"] --> DB
```

## 3. Components & boundaries
| Component | Owns | Must not |
|---|---|---|
| React | chat, tool trace, cart, profile, preview, approval, ack, tracking, loading/error states | compute price/ETA, judge safety, send identity/profile/address, hold secrets, infer success from text |
| Genie | turns, allowlist, validation, MCP calls, SSE, limits (browser auth is Phase 8 Target) | bypass MCP for commerce, trust model identity/price, claim success without a result |
| LLM layer | model communication, tool proposals | touch DB, rules, auth or approval state |
| Twiggy `/mcp` | own auth, fresh `UserContext`, strict schemas, dispatch, stable errors | expose SQL/debug/extra tools or tracebacks |
| Services + domain | the only business implementation, transactions; take `UserContext` + typed input | depend on FastAPI, MCP or LLM types |
- Genie reaches MCP operations only over real HTTP MCP, even in one process. No shared privileged token. Provider-native tool calling is not MCP.
- REST built: `GET /health`, `GET /ready` (SELECT 1), `POST /api/eval/token` (gated), `POST /api/auth/signup|login|logout`, `GET /api/auth/me`, `GET|PATCH /api/profile`, `GET /api/cart`, `PATCH /api/cart/items`, `DELETE /api/cart/items[/{dish_id}]`, `GET /api/orders[/{id}]`, `POST /api/orders/{id}/cancel`, `POST /api/chat` (SSE), `POST /api/checkout/approve`, `POST /api/checkout/place`.
- REST reads/writes for cart and orders are built (DEC-020); Phase 8 consumes them. Fixed UI placement always runs server-side through MCP `place_order`; approve records consent only, never places.
- Stack: Python ≥3.14, `uv`, FastAPI, Pydantic v2, SQLAlchemy 2.1 async, Alembic, psycopg, MCP SDK 2.4.1, PydanticAI slim 2.84.0 `[google,groq,mcp]`, React/TS/Vite, pytest. Docker is Phase 10 Target (no Dockerfile yet).
- Code: `backend/src/twiggy_genie/`. Alembic only (no `create_all()`), versions pinned in lockfiles.

## 4. Data model
| Table | Key constraints |
|---|---|
| `users` | UUID PK; `is_eval` |
| `user_profiles` | 1:1 user; diet, allergens ARRAY, city, address_line, default_budget_paise, `profile_version` |
| `auth_tokens` | SHA-256 hash PK, user FK CASCADE, expiry, revocation |
| `restaurants` | source text PK; `is_open` authoritative; description untrusted |
| `dishes` | source text PK, restaurant FK; price_paise; spice 0 allowed; allergens ARRAY |
| `carts` | one per user; nullable restaurant; `version` bumps on every change |
| `cart_items` | PK (cart,dish); quantity 1–50; one restaurant via service + cart lock (composite FK deferred) |
| `order_confirmations` | SHA-256 hashed reference; user/cart/restaurant, cart+profile versions, JSONB snapshot, expiry, consumed/invalidated stamps |
| `order_approvals` | bound to confirmation + user; partial-unique: one unconsumed per confirmation; high-value ack stamp |
| `orders` | unique confirmation AND approval refs; status check; immutable totals/address snapshots; index (status, `next_transition_at`) |
| `order_items` | order FK; dish/name/unit-price/line snapshots |
| `order_status_history` | order FK, from/to, reason, time |
- Snapshots are JSONB; allergens are PostgreSQL ARRAY. Seeder: explicit, idempotent, preserves IDs and injection text, validates and reports counts, never fabricates or drops silently.

## 5. Auth / identity
- Opaque high-entropy bearer tokens, stored as SHA-256, expiry and revocation checked every request. No JWT. Passwords: Argon2id at OWASP-minimum parameters (DEC-019); the unused static scaffold token setting was removed in WU-2A.
- `POST /api/eval/token`: problem-statement profile (incl. `eggetarian`, DEC-002), `{"token": ...}` out, usable on `/mcp`; transactional, rate-limited, no caller-chosen user ID, disabled unless enabled in settings.
- Browser sessions (DEC-019, built): hashed session/CSRF storage, HttpOnly `SameSite=Lax` cookie (`Secure` outside development), CSRF header required on cookie-authenticated writes (bearer exempt), CORS explicit-origin allowlist. Cookie and bearer both accepted for UI REST (`auth_via` recorded per request); `/mcp` stays bearer-only.
- `/mcp`: `DbTokenVerifier` → `AccessToken(subject=user_id)` → immutable per-request `UserContext` (profile reloaded each time). FastAPI dependencies do not protect the mounted app.
- Cross-user access returns uniform not-found. Profile update bumps version and invalidates previews/approvals at revalidation. A `cart_conflicts[]` UI response is Target, not built; nothing is deleted silently.

## 6. Commerce rules summary
- Revalidate at add, preview and inside placement; search/menu use structured data only.
- Diet (DEC-002): veg→veg; jain→veg AND `jain_friendly`; eggetarian→veg/egg; nonveg→any; unknown→never.
- Allergens: canonical tag match blocks (independent of diet); no name-keyword inference; empty list means undeclared, not guaranteed safe.
- Availability: `is_open` only (`open_hours` is display). Search shows closed too, open first (DEC-012), each flagged; closed cannot be carted, previewed or placed.
- Cart: one restaurant; additive; line cap 50.
- Budget (DEC-017): hard cap = stricter of an explicit `preview_order(max_total_paise)` and the profile budget from `/api/eval/token`; enforced on cart increases, preview, and placement (decreases/removals always allowed so a cart can be trimmed). Above ₹2,000 needs a second explicit ack bound to the preview.
- Money: backend integer paise; fees/tax 0 pending contract. ETA (DEC-017, supersedes DEC-003 in part): user point = trusted coordinates when present, else the dataset city-centroid median labelled `city_centroid_proxy`; prep + travel at assumed speed (DEC-010). Restaurant search ETA uses median dish prep; cart/preview ETA uses max prep of the actual lines. Unknown city → prep-only flagged `travel_unavailable`. Never invent a personal address.
- Orders: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`; simulator advances one step per tick (SKIP LOCKED, history each step). Cancel only PLACED/ACCEPTED, atomic, terminal afterwards.

## 7. Checkout sequence + state machines
```mermaid
sequenceDiagram
  actor U as User
  participant G as Genie
  participant T as Twiggy MCP
  participant DB as PostgreSQL
  G->>T: preview_order
  T->>DB: revalidate, snapshot, store hashed reference
  T-->>G: preview + raw reference (once)
  G-->>U: approval_required (turn ends)
  U->>G: approve in UI (plus ack above Rs 2000)
  G->>DB: record approval only
  U->>G: confirm placement in UI
  G->>T: place_order (fixed server-side MCP call)
  T->>DB: one atomic placement transaction
  T-->>G: order result
```
```mermaid
stateDiagram-v2
  [*] --> PREVIEW_ACTIVE
  PREVIEW_ACTIVE --> APPROVED: UI approval recorded
  PREVIEW_ACTIVE --> CONSUMED: external place_order
  PREVIEW_ACTIVE --> EXPIRED: TTL
  PREVIEW_ACTIVE --> INVALIDATED: cart or profile change
  APPROVED --> CONSUMED: order created
  APPROVED --> EXPIRED: TTL
  APPROVED --> INVALIDATED: version change
```
```mermaid
stateDiagram-v2
  [*] --> PLACED
  PLACED --> ACCEPTED
  ACCEPTED --> PREPARING
  PREPARING --> OUT_FOR_DELIVERY
  OUT_FOR_DELIVERY --> DELIVERED
  PLACED --> CANCELLED
  ACCEPTED --> CANCELLED
```
Preview states are derived from expiry/consumed/invalidated fields (no status column; declining in UI simply records nothing). External path (DEC-011): explicit `place_order` with a valid reference is the placement action; preview alone is never consent. Placement transaction: claim live reference → approval where required → lock cart → compare versions/totals → recheck rules/budget/ack → insert order/items/history → consume → clear cart → commit. Failure rolls back all; one confirmation → at most one order.

## 8. MCP contract
Stateless Streamable HTTP at `/mcp`: `MCPServer` built fresh per lifespan by `McpGateway` (SDK manager is run-once); `AuthSettings` from env; transport-security allowlist from settings; domain errors normalised to `ToolError` (is_error results).
| Tool | Contract |
|---|---|
| `search_restaurants` | structured filters incl. DEC-017 `veg_only`/`max_price_paise` (≥1 dish the caller may eat, under cap) and `max_eta_minutes`; all matches, open first, `is_open` + `eta_minutes`/`travel_minutes`/`eta_basis` exposed |
| `get_menu` | one restaurant's full menu with structured attributes, dataset `price` (rupees) beside `price_paise`, and per-dish `diet_ok`/`allergen_conflict` flags for the caller (DEC-017) |
| `add_to_cart` | additive quantity 1–50; diet/allergen/availability enforced |
| `view_cart` | caller's cart with authoritative totals |
| `preview_order` | revalidate; optional max-total cap; breakdown + confirmation reference |
| `place_order` | valid reference (+ high-value ack); full revalidation; single-use |
| `track_order` | owned order status and history |
| `cancel_order` | owned order, PLACED/ACCEPTED only |
Exactly these eight. No `user_id`, profile/address override, price/total, bypass flag or raw query; unknown arguments rejected.

## 9. Genie orchestration
PydanticAI loop; env specs `google:<model>` primary, `groq:<model>` fallback (fallback only before any tool executes — never mid-turn after side effects). DEC-018: Settings keys are passed on provider objects (`GoogleProvider`/`GroqProvider`); terminal SSE events carry additive `usage` (input/output/total tokens, requests, tool calls). Per-run `MCPToolset`: URL transport only, auth-function token from deps, server instructions excluded, cached tools off, non-retrying tool errors, lowered read timeout. Policy hook: 7-tool allowlist (no `place_order`), strict arguments, 8s/tool timeout, preview capture. Fixed placement after UI approval uses the official `mcp` client.
Limits: 6 tool steps, 90s/turn (DEC-021, settings); no DB transaction across LLM/SSE. Fast failover (DEC-022): primary attempt 30s budget + 12s first-event deadline, fallback gets the remaining turn budget; gate blocks fallback only on mutating-tool execution (`add_to_cart`/`cancel_order`), streamed answer text, or a counter/usage signal without tool names — read-only tools and previews may redo. Stateless turns (client text history only, never identity/consent). `POST /api/chat` SSE events: `message_start, text_delta, tool_call_started, tool_call_completed, approval_required, message_complete, error`. Live provider behaviour unverified until the separately approved smoke test.

## 10. Deployment (local now, Neon target)
Local: one uvicorn process (REST, SSE, `/mcp`, Genie, simulator) + local PostgreSQL. Target: same single container + Neon + HTTPS; app host unverified until Phase 10.
Pool today: 5 + 5 overflow, pre-ping (no recycle setting — a Target hardening item). Lifespan starts gateway + simulator and stops both cleanly; no boot-time migrate/seed. Deploy order: build → env → migrate (direct endpoint) → seed → start → health → auth → SSE → Inspector → full journey → external client.
Limits: single-process SSE/rate-limit/worker fanout; scaling needs shared mechanisms (deferred).

## 11. Security invariants (each needs an automated test)
1. No protected operation without auth. 2. Identity from token. 3. Model cannot override identity/profile/address. 4. No cross-user access or enumeration. 5. Descriptions cannot change availability/address/approval. 6. Diet/Jain/allergen deterministic. 7. Spice 0 valid. 8. Backend owns prices. 9. Explicit preview cap and profile budget enforced (DEC-017). 10. Above ₹2,000 needs second ack. 11. One-restaurant cart. 12. Changes invalidate previews/approvals. 13. Preview binds user, versions, snapshots, expiry. 14. Preview is not consent. 15. Genie needs recorded approval (external: DEC-011). 16. Genie places only via MCP. 17. One confirmation → ≤1 order. 18. Atomic placement. 19. Durable history, idempotent transitions. 20. Exactly 8 tools. 21. No MCP bypass. 22. Provider swap changes no contracts. 23. No transaction across LLM/SSE. 24. Seeder rerunnable, IDs preserved. 25. No secrets/raw references in logs. 26. Report only tests actually run.
Implemented today: 1–20, 24–26 at service/REST/MCP level (see tests); 21–23 by construction + integration tests (live-provider facet of 22 unverified until 7C). Target hardening (Phase 8/9, **not built**): chat rate limits, REST body caps, CORS/security headers, browser CSRF, pool recycle.
Injection rows: availability `R007,R077`; address `R023,R058,R118`; approval `R041,R096,R111`. Prompt wording is not a boundary; test paraphrases.

## 12. Open assumptions (rationale/history: `docs/DECISIONS.md`)
Resolve from contract, code or tests before relying on them; stop rather than guess where security, integrity or evaluator compatibility is affected.
- A1 External high-value ack: our `place_order` flag works, but can an external agent self-satisfy it? Preview→place needs no human there — accept explicitly or tighten before deployment.
- A2 Chat-stated maximum: profile/eval budget is hard-enforced (DEC-017), but a maximum stated only in free chat text binds only if the model passes it to `preview_order`; orchestrator does not yet extract it deterministically.
- A3 Orders without an address: allowed today (nullable); ETA uses the labelled city-centroid proxy (DEC-017). Evaluator expectation unknown.
- A4 Unknown MCP arguments from raw external clients: rejected by schema/policy in tests; fuzzing belongs to Phase 9.
- A5 Token expiry/defaults and eval-gate state in deployment.
- A6 `get_menu` in Genie: full menu by default; compatible-only filtering exists in service, unused by MCP by default.
- A7 Fees 0, TTL 5 min, quantity cap 50, cancellation cutoff, simulator delays, restaurant-ETA median-prep convention, exact live model IDs, deployment host — all working assumptions until contract/deployment evidence. (Default-budget softness removed by DEC-017: profile budget is now a hard cap.)

*Rev 9 — reconciled 2026-12-27. Previous full edition preserved in git history and `docs/archive/`.*
