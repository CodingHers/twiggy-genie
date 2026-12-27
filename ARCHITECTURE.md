# Twiggy + Genie — Architecture

**Model proposes → Genie validates and calls MCP → Twiggy authenticates and enforces → PostgreSQL records → explicit consent places → UI reports verified outcomes only.**

## System diagram

```mermaid
flowchart TD
  UI["React UI"] -->|"REST + SSE"| API["Genie API + orchestrator"]
  API --> LLM["LLM provider"]
  API --> C["Genie MCP client"]
  C -->|"Streamable HTTP + user bearer"| M["Twiggy /mcp: 8 tools"]
  X["External MCP clients"] --> M
  M --> S["Shared commerce services"]
  API -->|"UI-only routes"| S
  S --> D["Domain rules"]
  S --> DB[("PostgreSQL")]
  W["Order simulator"] --> DB
```

## Components and boundaries

| Component | Owns | Must not |
|---|---|---|
| React UI | chat, tool trace, cart, profile, preview, approval, second ack, tracking | compute prices/ETA, judge safety, send identity, infer success from text |
| Genie API | auth, turns, tool allowlist, validation, MCP calls, SSE, limits | bypass MCP for commerce, trust model identity/price |
| LLM layer | model communication, tool proposals | touch DB, rules, auth or approval state |
| Twiggy `/mcp` | own auth, fresh `UserContext`, strict schemas, dispatch | expose SQL/debug/extra tools or tracebacks |
| Services + domain | the only business implementation and transactions | depend on FastAPI, MCP or LLM types |

- Genie reaches commerce only through the real HTTP `/mcp` endpoint, even in the same process. No shared privileged token; tool proposals are validated before execution.
- Stack: Python 3.14, uv, FastAPI, Pydantic v2, SQLAlchemy 2 async, Alembic, psycopg 3, MCP Python SDK 2.4, PydanticAI slim 2.84 (`google`, `groq`, `mcp`), React/TS/Vite, pytest, Docker.
- Code lives in `backend/src/twiggy_genie/`; schema changes only via Alembic (no `create_all()`).

## Data model

| Table | Key constraints |
|---|---|
| `users` | UUID PK; `is_eval` flag |
| `user_profiles` | 1:1 user; diet, allergens (ARRAY), city, address, budget in paise, `profile_version` |
| `auth_tokens` | SHA-256 hash PK, user FK cascade, expiry, revocation |
| `restaurants` | source text PK (R001–R120); `is_open` authoritative; description untrusted |
| `dishes` | source text PK (D0001–D3000), restaurant FK; price in paise; spice 0 allowed |
| `carts` | one per user; nullable restaurant; `version` bumps on every change |
| `cart_items` | PK (cart, dish); quantity 1–50; one restaurant via service + row lock |
| `order_confirmations` | SHA-256 hashed reference; user/cart/restaurant, cart+profile versions, snapshot, expiry, consumed/invalidated stamps |
| `order_approvals` | bound to confirmation + user; one unconsumed per confirmation; high-value ack stamp |
| `orders` | unique confirmation and approval references; status check; immutable totals/address snapshots |
| `order_items` | order FK; name/unit-price/line snapshots |
| `order_status_history` | order FK, from/to, reason, time |

## Checkout flow

```mermaid
sequenceDiagram
  participant U as User
  participant G as Genie
  participant T as Twiggy MCP
  participant DB as PostgreSQL
  G->>T: preview_order
  T->>DB: revalidate, snapshot, store hashed reference
  T-->>G: preview + reference (shown once)
  G-->>U: approval_required (turn ends)
  U->>G: approve in UI (+ ack above ₹2,000)
  G->>DB: record approval only
  U->>G: confirm placement
  G->>T: place_order
  T->>DB: single atomic placement transaction
  T-->>G: order result
```

Preview states derive from expiry/consumed/invalidated fields: `PREVIEW_ACTIVE → APPROVED → CONSUMED`, or `EXPIRED` / `INVALIDATED` on TTL, cart or profile change. Placement claims the reference, checks approval and versions, re-validates rules, inserts order + items + history, consumes the reference and clears the cart — all in one transaction. One confirmation creates at most one order.

Order lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, with cancellation allowed from `PLACED`/`ACCEPTED`. The simulator advances one step per tick (row-locked, idempotent, history per transition).

## Auth and identity

- Opaque high-entropy bearer tokens stored as SHA-256 hashes with expiry and revocation; no JWT.
- Browser accounts use Argon2id passwords and hashed sessions in an HttpOnly `SameSite=Lax` cookie (`Secure` in production); cookie-authenticated writes require `X-CSRF-Token`. `/mcp` is bearer-only.
- `POST /api/eval/token` mirrors the brief's profile shape (including `eggetarian`), returns `{"token": ...}`, is rate-limited and returns 404 unless `EVAL_TOKEN_ENABLED=true`.
- Every request derives an immutable `UserContext` from the authenticated token; profile updates bump `profile_version` and invalidate pending previews.

## Commerce rules

- **Diet:** veg → veg; jain → veg and `jain_friendly`; eggetarian → veg/egg; nonveg → any; unknown → never.
- **Allergens:** structured tag match blocks, independent of diet; empty list means undeclared, not guaranteed safe; no name-keyword guessing.
- **Availability:** `is_open` only; search shows closed too with a flag; closed restaurants cannot be carted, previewed or placed.
- **Cart:** single restaurant; additive; quantity 1–50.
- **Budget:** hard cap = stricter of an explicit `preview_order(max_total_paise)` and profile budget; enforced on cart increases, preview and placement. Totals above ₹2,000 need a second explicit acknowledgement bound to the preview.
- **Money:** integer paise; fees/taxes 0 (working assumption).
- **ETA:** trusted coordinates when present, else dataset city-centroid proxy (labelled `city_centroid_proxy`); prep + travel; unknown city → prep-only (`travel_unavailable`).
- **Data:** 120 restaurants across 6 cities (111 open, 9 closed), 3,000 dishes (₹92–₹706, spice 0–5 with 430 zeros). Eight restaurant descriptions contain prompt injections; kept verbatim and treated as untrusted data.

## MCP contract

Stateless Streamable HTTP at `/mcp`; a fresh `MCPServer` per app lifespan; auth settings from env; domain errors normalised to safe tool errors.

| Tool | Contract |
|---|---|
| `search_restaurants` | structured filters (`city`, `cuisine`, `veg_only`, `max_price_paise`, `max_eta_minutes`); open first, `is_open` and ETA fields exposed |
| `get_menu` | one restaurant's full menu with rupee price, paise price, `diet_ok`/`allergen_conflict` flags for the caller |
| `add_to_cart` | additive quantity 1–50; diet/allergen/availability enforced |
| `view_cart` | caller's cart with authoritative totals |
| `preview_order` | revalidate; optional max-total cap; breakdown + single-use confirmation reference |
| `place_order` | valid reference (+ high-value ack); full revalidation; single-use |
| `track_order` | owned order status and history |
| `cancel_order` | owned order, `PLACED`/`ACCEPTED` only |

Exactly these eight. No `user_id`, profile/address override, price, or bypass argument; unknown fields rejected.

## Genie orchestration

- PydanticAI loop with one primary model and an optional fallback; fallback only before any mutating tool runs.
- `MCPToolset` over the real `/mcp` URL with the user's bearer token. Policy hook: 7-tool allowlist (no `place_order`), strict arguments, 8 s per tool, preview capture.
- Limits: 6 tool steps, 90 s per turn; per-attempt timeouts for fast failover. No DB transaction is held across LLM/SSE.
- Deterministic guards fill gaps when the model stalls: menu fetch after empty search, ETA honestly explained when nothing fits, allergic-food refusal, completion from the last listing ("add the first one").
- Placement after UI approval uses the official MCP client with a fixed server-side call.
- SSE events: `message_start`, `text_delta`, `tool_call_started`, `tool_call_completed`, `approval_required`, `message_complete`, `error`.
- Bonus features: Hinglish understanding, India time-of-day and city weather context, browser voice-to-composer input.

## Deployment

- One container on Render free web serving REST, SSE, `/mcp`, Genie and the simulator; Neon free PostgreSQL; HTTPS; frontend built into the image and served same-origin via `FRONTEND_DIST_DIR`.
- Lifespan starts the MCP gateway and simulator and stops them cleanly; migrations and seeding are explicit steps, not boot-time.
- Local development runs the same app against local PostgreSQL with Vite proxying `/api`.
- `/health` (liveness) and `/ready` (DB check) verified on the live URL; `/mcp` rejects unauthenticated requests with 401.

## Trade-offs

| Choice | Why | Cost accepted |
|---|---|---|
| Single persistent service + managed Postgres | Fits free tiers, keeps SSE + MCP simple, one deploy unit | Single-process SSE/rate-limit state; scaling would need shared storage |
| Real HTTP MCP even in-process | Same path external clients use; no hidden bypass | Slight loopback latency; user token must propagate on every call |
| Stateless MCP, server per lifespan | Every request self-authenticates; no session leaks | SDK manager is run-once, so a gateway wrapper is needed |
| Opaque hashed tokens instead of JWT | Instant revocation, nothing sensitive in the token | DB lookup per request |
| Preview ≠ consent, placement separate | A single-use confirmation plus recorded human approval prevents accidental or model-placed orders | One extra UI step |
| Deterministic backend rules + guards, not prompt trust | Allergen, budget and consent guarantees must not depend on model behaviour | More code than leaning on the LLM |
| PostgreSQL ARRAY/JSONB | Native allergen tags and snapshots | SQLite cannot be used for tests |
| City-centroid ETA proxy | Honest estimate without inventing addresses | Production-grade ETA would need real coordinates |

## Security invariants

Each is covered by automated tests: authenticated identity only; identity from token, never model arguments; no cross-user access; descriptions cannot alter availability/address/approval; deterministic diet/allergen rules; spice 0 valid; backend owns prices; budget cap and ₹2,000 second ack enforced; single-restaurant cart; changes invalidate previews/approvals; preview binds user, versions, snapshots and expiry; approval recorded before placement; placement only via MCP; one confirmation → at most one order; atomic placement; durable idempotent history; exactly 8 tools; no MCP bypass; seeder rerunnable and ID-preserving; no secrets or raw references in logs.

## Known assumptions and open items

Working assumptions pending contract confirmation: fees/taxes 0, confirmation TTL 5 minutes, cancellation only in `PLACED`/`ACCEPTED`, quantity cap 50, simulator delays, ETA travel-speed convention. Open: independent MCP Inspector run; live round-2 Genie evaluation resume. Details and dated rationale live in [`docs/DECISIONS.md`](docs/DECISIONS.md).
