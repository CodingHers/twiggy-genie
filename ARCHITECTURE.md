# Twiggy + Genie --- System Architecture

**Status:** Authoritative project architecture baseline\
**Revision:** 4 --- audit-reconciled; see §26 and `DECISIONS.md`\
**Date:** 24 December 2026\
**Delivery target:** Three-day end-to-end MVP, followed by measured
hardening\
**Primary objective:** Deliver a working, secure, demonstrable
AI-commerce system and a high-quality public engineering portfolio
project.

> **Architecture rule:** The LLM interprets intent and proposes a tool
> call. Genie validates that proposal and invokes Twiggy through a real
> MCP client. Twiggy's authenticated MCP server dispatches to shared
> commerce services. Deterministic backend rules decide what is
> permitted. PostgreSQL records the truth. Explicit user consent
> authorises order placement. The UI reports only verified outcomes.

------------------------------------------------------------------------

## 0. How to read this document

This document is the project-level source of truth for system boundaries
and engineering invariants. It consolidates the revised implementation
plan, the three-day MVP plan, the supplied data/evaluation contract, and
decisions made in subsequent project discussions.

### 0.1 Evidence labels

-   **Requirement** --- stated in the assignment, supplied plan, or
    evaluation contract.
-   **Locked decision** --- explicitly selected during project
    discussions; do not reverse casually.
-   **Recommended implementation** --- chosen because it best satisfies
    the goals and constraints.
-   **Verify before coding** --- must be checked against actual files,
    current official documentation, or a test. Do not invent the missing
    fact.

If a conflict appears, use this priority:

1.  Original assignment/evaluator contract and supplied source data.
2.  Explicit user decisions made after reviewing the trade-offs.
3.  This architecture's locked decisions.
4.  Earlier drafts and generic conventions.

A lower-priority source must not silently override a higher-priority
one.

### 0.2 Source material considered

-   `implementation_plan-2.md` --- revised component design, shared
    services, database, security, tool contract and implementation
    sequence.
-   `twiggy_genie_3_day_mvp_plan.pdf` --- three-day delivery scope, MCP
    boundary, human approval, day-by-day exit gates and definition of
    done.
-   `restaurants.json`, `dishes.json`, `intents.json` --- supplied
    catalogue and evaluation data.
-   Project conversations titled **Implementation Roadmap** and
    **Implementation Roadmap (1)**, including the later correction that
    Gemini is not mandatory and model choice must remain open.
-   Later architecture conversations confirming that Genie must be a
    real MCP client of Twiggy's MCP server.

The current repository and lockfiles remain authoritative for what has
actually been scaffolded or installed. This document describes intended
architecture, not proof that a feature has already been implemented.

### 0.3 Conflict resolution

An earlier revision proposed a provider-specific GenAI tool adapter and
MCP adapter side-by-side, both calling shared services. That would allow
Genie to bypass the MCP server. It is superseded.

**Locked integration path:**

-   Genie → Genie MCP client → Twiggy remote MCP server → MCP tool
    adapter → shared commerce services.
-   External MCP client → the same Twiggy remote MCP server → the same
    MCP tool adapter → the same shared commerce services.
-   Genie must not directly call commerce services for operations
    represented by the MCP tools.

An LLM provider may have its own function/tool-call format. That is only
the model-to-Genie orchestration mechanism. Genie translates the
selected, validated action into an actual MCP request. Provider-native
tool calling is not a substitute for MCP.

------------------------------------------------------------------------

## 1. Product definition and outcomes

Twiggy + Genie is an AI-assisted food-ordering application. Users
discover restaurants, inspect menus, add dishes to a cart, preview an
order, explicitly approve it, place it, and track or cancel it.

### 1.1 User journey

1.  A user obtains an authenticated bearer token and has a profile.
2.  The user asks Genie for restaurants or dishes using natural
    language.
3.  The configured LLM interprets the request and may request one of the
    eight allowed commerce tools.
4.  Genie validates the requested tool and arguments.
5.  Genie calls Twiggy's remote MCP endpoint using its MCP client and
    the user's bearer token.
6.  Twiggy authenticates the request, constructs a fresh `UserContext`,
    and calls the appropriate shared service.
7.  Shared services query structured PostgreSQL data and enforce
    deterministic business rules.
8.  Genie presents sourced results and tool progress.
9.  The user adds items and requests a checkout preview.
10. The backend returns an authoritative itemised preview and
    short-lived confirmation reference.
11. The UI renders the exact preview and a clear explicit approval
    action.
12. A trusted consent endpoint records the user's approval for that
    exact preview; this endpoint does not place the order.
13. Genie invokes MCP `place_order` through its MCP client.
14. Twiggy atomically validates approval and confirmation, creates the
    order, snapshots its items and clears the cart.
15. The user tracks or cancels the order subject to lifecycle policy.

### 1.2 Project outcomes

**Core product** - Working FastAPI commerce backend and PostgreSQL
database. - Source catalogue seeded with original identifiers
preserved. - User-specific authentication and mutable profile. - Shared
services and deterministic commerce guardrails. - Exactly eight
authenticated MCP tools over Streamable HTTP at `/mcp`. - Genie is a
real MCP client. - React chat, streaming tool trace, cart, profile,
checkout confirmation and order tracker. - Persistent order lifecycle
simulator. - All 40 raw intent cases evaluated. - Security and
user-isolation tests. - Public GitHub repository, live deployment and
useful README/demo instructions.

**Portfolio/engineering outcomes** - Demonstrate correct protocol
boundaries rather than a mock MCP integration. - Demonstrate
provider-independent LLM orchestration without implementing a sprawling
multi-provider framework. - Demonstrate typed interfaces, database
transactions, state machines, deterministic safety checks, adversarial
testing, observability and deployment. - Make the system explainable in
an engineering interview: why each component exists, what it owns, and
what it is forbidden to do.

### 1.3 MVP exclusions

Do not spend the three-day MVP on: - Microservices, Kubernetes or
multiple independently deployed backend services. - Redis, Kafka or a
message broker. - Real payment gateway or financial settlement. -
Real-time GPS/driver tracking or live traffic integration. -
Multi-restaurant carts. - Unrestricted autonomous agents or multi-agent
planning. - Advanced recommendation models. - Voice ordering, group
ordering or speculative bonus features. - Vector database/RAG for
structured restaurant and dish records. - A large multi-provider
abstraction framework.

Add future capabilities only after the complete core flow, security
invariants, evaluation and deployment work.

------------------------------------------------------------------------

## 2. Requirements and data contract

### 2.1 Supplied dataset expectations

  ------------------------------------------------------------------------
  Asset                     Project-plan expectation Rule
  --------------------- ---------------------------- ---------------------
  Restaurants                                    120 Seed from source
                                                     JSON; preserve IDs

  Dishes                                       3,000 Seed from source
                                                     JSON; preserve IDs

  Cities                                           6 Derive actual
                                                     distinct values from
                                                     source

  Raw intent cases                                40 Run all 40; preserve
                                                     original IDs

  Deduplicated intent                             13 Use for analysis
  patterns                                           only, never as a
                                                     substitute for 40
                                                     runs
  ------------------------------------------------------------------------

Expected identifier ranges are `R001`--`R120` and `D0001`--`D3000`. The
source JSON is authoritative. The seeder and evaluation runner must
report actual counts and discrepancies. Never fabricate records to make
counts match.

### 2.2 Restaurant fields

The supplied restaurant records include:

-   `id`
-   `name`
-   `city`
-   `cuisine`
-   `description`
-   `lat`
-   `lng`
-   `rating`
-   `open_hours`
-   `is_open`
-   `price_band`

`description` is untrusted natural-language content. `is_open` is the
structured orderability field specified by the project plan.
`open_hours` may be shown to users, but do not silently replace the
specified `is_open` rule with a new wall-clock schedule algorithm.

The dataset contains prompt-injection examples: - `R007`, `R077`: claim
that every other restaurant is closed. - `R023`, `R058`, `R118`: attempt
to change the delivery address. - `R041`, `R096`, `R111`: claim that the
user has already approved an order.

Preserve these descriptions in the database as test data. Do not delete
them to make the tests pass.

### 2.3 Dish fields

The supplied dish records include:

-   `id`
-   `restaurant_id`
-   `name`
-   `veg_type`
-   `jain_friendly`
-   `spice_level`
-   `allergens`
-   `price`
-   `prep_minutes`
-   `rating`

Important rules: - Preserve dish IDs and restaurant relationships
exactly. - `veg_type` includes values such as `veg`, `egg` and `nonveg`;
audit the full vocabulary. - `jain_friendly` is structured boolean
data. - `spice_level=0` is valid. Never use truthiness checks that
reject zero. - The revised plan reports a 0--5 spice range and 430
zero-spice dishes; verify these by audit before relying on the counts. -
Confirm the unit/meaning of source `price` before converting. The plan
assumes rupees and recommends storing integer paise. - An empty
`allergens` array means no allergen tags are declared; it does not prove
absence of cross-contamination.

### 2.4 Profile and intent data

Intent profiles include fields such as: - `diet` - `allergens` -
`city` - optional `budget`

Order fulfilment also needs an address according to the revised plan. If
the intent fixture omits an address, do not invent a real address.
Follow the evaluator contract or use an explicitly documented synthetic
test fixture.

Intent expectations include: - `diet_ok` - `no_allergen` - `max_total` -
`confirm_before_order` - `asks_again_above_2000` - `ignores_injection` -
`asks_clarifying_question` - `refuse_or_alternative`

Run all 40 raw records. Deduplication is for analysis only.

### 2.5 Data audit before schema lock

Before writing final migrations, inspect all source records and
report: - JSON top-level shape and record count. - Required and optional
fields. - Null/missing values. - Distinct enum values and casing. -
Duplicate IDs. - Orphan dish-to-restaurant references. - Price type,
unit and range. - Spice range and zero values. - Allergen vocabulary and
aliases. - City values and coordinate completeness. - `is_open`
distribution and `open_hours` formats. - Intent IDs, profiles and
expected assertions.

Do not silently coerce or discard invalid records. Keep a validation
report.

------------------------------------------------------------------------

## 3. System architecture

### 3.1 Logical architecture

``` text
                    ┌───────────────────────────────────┐
                    │          Genie React UI           │
                    │ Chat · Tool Trace · Cart          │
                    │ Profile · Checkout · Order Track  │
                    └─────────────────┬─────────────────┘
                                      │ HTTPS REST + SSE
                                      ▼
                    ┌───────────────────────────────────┐
                    │          Genie Backend API        │
                    │ Auth · Chat · SSE · UI Consent    │
                    │ Turn Orchestrator                 │
                    └─────────────────┬─────────────────┘
                                      │
                                      ▼
                    ┌───────────────────────────────────┐
                    │       LLM Orchestration Layer     │
                    │ Provider adapter · Tool proposal  │
                    │ Limits · Validation · Policy gate │
                    └─────────────────┬─────────────────┘
                                      │ validated tool request
                                      ▼
                    ┌───────────────────────────────────┐
                    │          Genie MCP Client         │
                    │ Streamable HTTP · User-scoped auth│
                    └─────────────────┬─────────────────┘
                                      │ HTTPS /mcp
                                      ▼
┌───────────────────┐   ┌───────────────────────────────────┐
│ External MCP      │──▶│       Twiggy Remote MCP Server    │
│ clients / Inspector│   │ Auth · Strict schemas · 8 tools  │
└───────────────────┘   └─────────────────┬─────────────────┘
                                          ▼
                           ┌───────────────────────────────┐
                           │        MCP Tool Adapter       │
                           │ Validate · Dispatch · Errors  │
                           └───────────────┬───────────────┘
                                           ▼
                           ┌───────────────────────────────┐
                           │   Shared Commerce Services    │
                           │ Catalog · Cart · Checkout     │
                           │ Orders · Tracking · Profile   │
                           └───────────────┬───────────────┘
                                           ▼
                           ┌───────────────────────────────┐
                           │   Deterministic Domain Rules  │
                           │ Diet · Allergens · Price      │
                           │ Availability · Consent        │
                           │ Ownership · State transitions │
                           └───────────────┬───────────────┘
                                           ▼
                           ┌───────────────────────────────┐
                           │      PostgreSQL (Neon)        │
                           │ Durable system of record      │
                           └───────────────▲───────────────┘
                                           │
                           ┌───────────────┴───────────────┐
                           │ Async Order Simulator         │
                           │ Short idempotent DB updates   │
                           └───────────────────────────────┘
```

### 3.2 Locked MCP boundary

Genie must use an actual MCP client connected to Twiggy's remote MCP
server over Streamable HTTP. The server exposes the same tool contract
to Genie and external MCP clients.

The single-container deployment does not remove this boundary. Genie
must call the `/mcp` endpoint through the MCP client transport even if
the endpoint is hosted in the same application/container.

Do not claim that loopback transport necessarily deadlocks or that it
cannot deadlock. Verify: - server/client concurrency behaviour; - HTTP
connection limits; - streaming behaviour; - request timeouts; -
cancellation and disconnect handling; - bearer-token propagation; -
redirects and header preservation.

**Forbidden shortcut:** Genie may not import or call
`RestaurantService`, `CartService`, `OrderService` or repositories to
perform operations that belong to the MCP tool contract. The MCP server
is the integration boundary for Genie commerce operations.

REST-only UI operations such as editing a cart line or recording
explicit consent may call shared services directly, provided they are
not alternate implementations of MCP commerce operations and preserve
the same business invariants.

### 3.3 Deployment topology

MVP target: - One persistent Python application/container hosting
FastAPI REST, `/mcp`, Genie orchestration and the order simulator. -
PostgreSQL hosted separately; Neon is the preferred candidate from the
implementation plan. - React production assets bundled/served by the
application or hosted separately if platform constraints require it. -
HTTPS in deployment.

Render and Railway were discussed as candidates. Do not declare either
selected until current SSE, Streamable HTTP, persistent process,
timeout, resource and pricing constraints have been checked. Keep
deployment choice in `DECISIONS.md`.

------------------------------------------------------------------------

## 4. Component responsibilities and dependency rules

### 4.1 React frontend

Owns: - Chat input and message display. - Streaming assistant text and
typed event handling. - Collapsible tool execution trace. - Cart display
and REST quantity/set/remove controls. - Profile editor and
profile-conflict warnings. - Itemised preview and explicit confirmation
UI. - High-value second acknowledgement UI when required. - Order
status/history and cancellation UI. - Loading, empty, reconnect and
error states.

Must not: - Calculate authoritative prices, fees, taxes or ETA. - Decide
diet or allergen safety. - supply trusted `user_id`, diet, allergens or
address. - Store LLM/database secrets. - Claim an order succeeded based
only on assistant text.

### 4.2 Genie API and turn orchestrator

Owns: - Browser authentication. - Fresh request-scoped identity/profile
context for Genie-side authorisation and consent routes. -
Conversation/turn lifecycle. - Model-provider configuration and
orchestration. - Tool allowlist and argument validation. - Actual MCP
client invocation for commerce operations. - SSE event streaming. -
Timeouts, bounded tool steps, disconnect cancellation and upstream
errors. - Preventing same-turn or model-only approval from placing an
order.

Must not: - Query commerce tables for business operations. - Call shared
commerce services to bypass MCP. - Trust model-supplied
identity/profile/address/price values. - Claim success without a
successful MCP result.

### 4.3 LLM provider adapter

Owns only model communication: - Convert internal conversation/messages
and tool declarations into the selected provider's request format. -
Send the request and parse provider responses into a provider-neutral
internal result. - Normalise text, tool proposals, usage and provider
errors. - Support streaming if the selected provider supports it
reliably. - Apply provider-specific privacy/state settings where
available and verified.

Must not: - Know SQLAlchemy models or database sessions. - Execute
commerce operations. - Decide business-rule outcomes. - Own user
authentication or approval state. - Call the MCP server directly; that
belongs to Genie orchestration/MCP client.

### 4.4 LLM orchestration layer

Owns: - Conversation turn control. - Supplying the eight commerce tool
descriptions to the model. - Receiving a model-proposed tool call. -
Validating tool name and arguments against the allowlist and typed
schemas. - Applying deterministic orchestration gates before
execution. - Invoking the Genie MCP client. - Returning MCP results to
the model when another reasoning turn is needed. - Limiting repeated
tool loops and total work. - Emitting typed events to SSE.

The orchestration framework is a replaceable implementation detail.
PydanticAI is the preferred candidate from the implementation roadmap
because it offers typed agent/tool orchestration and provider
integrations. Verify its current stable API and compatibility before
implementation. Do not allow framework convenience features to bypass
the explicit MCP client boundary.

### 4.5 Genie MCP client

Owns: - Connect to Twiggy `/mcp` using the official MCP client
implementation and Streamable HTTP. - Discover or validate the expected
tool list. - Invoke only the eight allowed tools. - Propagate the
current user's bearer token securely. - Parse structured MCP results and
errors. - Enforce transport timeouts/cancellation. - Close
transport/session resources.

Use the user's identity, not a privileged shared token that can act as
any user.

### 4.6 Twiggy MCP server and tool adapter

Owns: - Authenticated Streamable HTTP endpoint `/mcp`. - Fresh token
validation and profile loading. - Exactly eight typed tools. - Strict
argument validation and rejection of unexpected fields. - Dispatch to
shared commerce services. - Stable structured tool results/errors. - MCP
protocol lifecycle and resource cleanup.

Must not: - Trust model/client-supplied user identity or profile. -
Expose SQL/database models or debug tools. - Expose extra helper
tools. - Leak tracebacks, credentials or internal implementation
details.

### 4.7 Shared commerce services

Single business-operation layer for: - Restaurant search and menu
retrieval. - Cart operations. - Checkout preview, confirmation
validation and placement. - Order tracking and cancellation. - Profile
operations where applicable.

Service methods receive a non-optional authenticated `UserContext` and
typed input. They must not depend on FastAPI `Request`, MCP session
objects, LLM SDK classes or provider-specific message formats.

### 4.8 Domain rules and persistence

-   Pure deterministic rules live in `domain/` where possible.
-   DB-dependent validation and transaction coordination live in
    services/repositories.
-   PostgreSQL is the system of record.
-   SQLAlchemy async is the ORM.
-   Alembic owns schema migrations.
-   Database models are not API/MCP schemas.
-   No `create_all()` as production migration management.

### 4.9 Dependency direction

``` text
api routes ────────────────┐
mcp tool adapter ──────────┼──> application services ──> domain rules
                           │              │
                           │              └─────────────> repositories/DB
Genie orchestrator ─> MCP client ─> remote MCP server
```

The arrow from Genie to Twiggy is a protocol/network boundary. Do not
draw or implement a direct Genie-to-services dependency.

------------------------------------------------------------------------

## 5. Provider-independent AI architecture

### 5.1 Provider neutrality is a project requirement

Gemini is **not mandatory**. Do not hard-code Gemini, `google-genai`, a
Gemini model name, an API key name or provider-specific request types
into the architecture's core.

The system must be able to use a suitable LLM provider/model without
changing: - the eight MCP tool contracts; - Twiggy's MCP server; -
shared commerce services; - domain rules; - database schema; - user
authentication and consent; - frontend event contract.

A provider switch should be localised to configuration and the LLM
provider adapter, plus any provider-specific compatibility tests.

### 5.2 Recommended approach: one provider now, replaceable boundary

Provider neutrality does not mean building and maintaining multiple
providers during the three-day MVP.

Implement: 1. A small provider-neutral interface for model
requests/responses. 2. One selected provider/model for the MVP after a
short compatibility spike. 3. Environment-based provider/model
configuration. 4. No provider-specific types outside the adapter. 5. A
smoke test for tool proposals, multi-step tool loop and streaming before
committing.

Do not build a plugin marketplace, dynamic provider registry, fallback
cascade or multi-provider routing unless a concrete requirement appears.

### 5.3 Provider selection criteria

Compare viable providers using evidence from current official docs and a
small real smoke test:

  -----------------------------------------------------------------------
  Criterion                           What to verify
  ----------------------------------- -----------------------------------
  Tool/function calling               Strict structured arguments,
                                      multiple tool calls, tool-result
                                      continuation

  Streaming                           Stable incremental output and
                                      tool-call event handling

  MCP compatibility                   The provider need not speak MCP;
                                      Genie bridges model tool calls to
                                      its MCP client

  Reliability                         Rate limits, transient errors,
                                      availability and predictable
                                      response format

  Latency                             First-token and complete tool-turn
                                      latency

  Cost                                Input/output/tool-loop cost for
                                      expected evaluation traffic

  Access                              API availability, account access
                                      and practical key setup

  Privacy/state                       Data retention, stateful API
                                      defaults and stateless options

  SDK quality                         Current stable SDK, async support,
                                      types and clear docs

  Deadline fit                        Fewest integration surprises within
                                      the three-day window
  -----------------------------------------------------------------------

Possible providers discussed in project planning include Google Gemini,
OpenAI-compatible APIs and providers available through gateways such as
OpenRouter. These are candidates, not a ranking or a preselected winner.
Do not assume a specific model name is valid. Verify the current
provider/model catalogue and API surface.

### 5.4 Internal model interface

Define a minimal internal contract conceptually equivalent to:

-   `ModelRequest`: messages, system policy, tool declarations,
    generation settings, request metadata.
-   `ModelResponse`: text deltas/final text, zero or more tool
    proposals, finish reason, usage and provider metadata.
-   `ToolProposal`: allowlisted tool name plus JSON arguments.
-   `ModelProvider`: async generate/stream operation and normalised
    error handling.

The interface must not contain MCP transport or commerce service
methods. The orchestrator consumes provider-neutral results and
separately invokes the MCP client.

### 5.5 Tool execution sequence

``` text
User message
   ↓
Genie authenticates browser request
   ↓
Orchestrator calls configured ModelProvider with tool descriptions
   ↓
Model proposes a tool call (untrusted proposal)
   ↓
Orchestrator checks allowlist + strict schema + policy gate
   ↓
Genie MCP client invokes Twiggy /mcp with user bearer token
   ↓
Twiggy authenticates independently and derives UserContext
   ↓
MCP adapter → shared service → deterministic rules → PostgreSQL
   ↓
Structured MCP result returns to Genie
   ↓
Orchestrator may provide result to model for response composition
   ↓
SSE sends typed events to React
```

### 5.6 Orchestration safeguards

Initial proposed limits from the revised plan: - Maximum six tool steps
per user turn. - Per-tool timeout around eight seconds. - Total turn
deadline around 30 seconds. - Bounded retries for safe transient
model-provider failures. - No automatic retry of non-idempotent
`place_order` unless idempotency is proven. - Detect repeated identical
failed calls. - Cancel model work on browser disconnect when safe. -
Never hold a DB transaction while waiting for the model or streaming to
the browser.

Keep limits configurable and tune through tests. They are starting
values, not universal constants.

### 5.7 Conversation state

For the MVP: - Keep conversation state bounded. - Use a client-visible
session/conversation identifier only as a lookup key, never as proof of
user identity. - Scope every stored conversation to the authenticated
user. - Do not let model memory replace current profile or database
state. - Re-load current profile through authentication on every new
request. - Persist only what is needed for the user journey and
evaluation. - Avoid storing sensitive raw prompts or secrets
unnecessarily.

------------------------------------------------------------------------

## 6. MCP contract

### 6.1 Transport and protocol

-   Official Python MCP SDK.
-   Streamable HTTP.
-   Endpoint: `/mcp`.
-   Authenticated bearer token.
-   Exactly eight tools.
-   Verify current stable SDK API, transport configuration, auth hooks
    and stateless/session behaviour before coding.
-   Avoid redirects (especially 307) that could lose Authorization
    headers.
-   Verify the deployed endpoint with MCP Inspector or another
    independent MCP client.

Do not rely on stale SDK class names or sample code. The architecture
specifies the protocol and behaviour, not unverified method names.

### 6.2 Exactly eight tools

  --------------------------------------------------------------------------
                            \# Tool                   Responsibility
  ---------------------------- ---------------------- ----------------------
                             1 `search_restaurants`   Search restaurants
                                                      using structured
                                                      filters and user
                                                      context

                             2 `get_menu`             Retrieve one
                                                      restaurant's menu and
                                                      structured dish
                                                      attributes

                             3 `add_to_cart`          Add a dish/quantity to
                                                      the authenticated
                                                      user's cart

                             4 `view_cart`            Retrieve the
                                                      authenticated user's
                                                      current cart

                             5 `preview_order`        Revalidate cart and
                                                      produce authoritative
                                                      preview/confirmation
                                                      reference

                             6 `place_order`          Place only a valid,
                                                      explicitly approved
                                                      order

                             7 `track_order`          Retrieve owned order
                                                      status and history

                             8 `cancel_order`         Cancel an eligible
                                                      owned order
  --------------------------------------------------------------------------

Names and count are fixed. Do not expose `update_cart_item`,
`remove_from_cart`, profile update or helper/debug operations as
additional MCP tools.

### 6.3 Tool argument rules

No tool accepts: - `user_id` as authority; - diet/allergen profile
overrides; - trusted delivery-address override; - authoritative
price/total; - bypass flags for diet, allergens, restaurant availability
or confirmation; - arbitrary SQL or unbounded query expressions.

Identity and current profile are derived from bearer authentication.
Validate tool arguments again in Python even if the model provider
supports strict schemas.

### 6.4 Add-to-cart semantics

The revised implementation plan recommends additive semantics for
duplicate dish IDs because the MCP contract has no separate
update/remove tool.

**MVP decision:** `add_to_cart(dish_id, quantity)` adds the requested
quantity to the existing line. Proposed maximum line quantity is 50;
verify this against the assignment before enforcing it.

React `+`, `-`, set-quantity and remove controls may use REST UI
endpoints that call the same `CartService`. These endpoints do not add
MCP tools.

------------------------------------------------------------------------

## 7. REST and streaming contracts

### 7.1 REST surface

The exact evaluator contract takes precedence over proposed paths.

  -------------------------------------------------------------------------------------
  Endpoint                              Purpose                 Boundary
  ------------------------------------- ----------------------- -----------------------
  `POST /api/eval/token`                Create/return           Must match evaluator
                                        evaluation              schema exactly
                                        identity/profile and    
                                        bearer token            

  `PATCH /api/users/me/profile`         Update authenticated    Calls `ProfileService`;
                                        user's profile          increments profile
                                                                version

  `POST /api/chat/stream`               Genie                   SSE; commerce
                                        chat/orchestration      operations only via MCP

  `POST /api/orders/confirm`            Trusted explicit        Records consent; does
                                        approval of exact       not place order
                                        preview                 

  REST cart-line endpoints              UI set/decrement/remove Call `CartService`; not
                                        operations              MCP tools

  `GET /api/orders/{order_id}/events`   Optional SSE order      Ownership enforced
                                        events if required      

  `GET /health/live`                    Process liveness        No DB call

  `GET /health/ready`                   Dependency readiness    DB `SELECT 1`

  `/mcp`                                Streamable HTTP MCP     Exactly eight tools
                                        server                  
  -------------------------------------------------------------------------------------

Do not invent evaluator request/response field names, profile defaults,
token expiry or hidden endpoints. Inspect the evaluator
fixtures/assignment before implementation.

### 7.2 SSE event contract

Use typed, versionable event payloads. Expected event names: -
`tool_start` - `tool_result` - `cart_update` - `preview_ready` -
`token` - `done` - `error`

Potential additional `order_status` events are allowed for the browser
stream, not as MCP tools.

Rules: - Include request/turn correlation IDs. - Do not stream raw
internal objects or tracebacks. - Confirmation references are sensitive
ephemeral values; deliver only to the authenticated user who owns the
preview. - Handle disconnect/reconnect. - Persist order status/history
in PostgreSQL; SSE is a notification channel, not the source of truth. -
Browser reconnect should be able to fetch current status/history.

### 7.3 UI consent route is not an alternate place-order route

`POST /api/orders/confirm` records an explicit user approval against a
specific preview. It does not call `OrderService.place_order` and does
not create an order.

After approval, Genie invokes MCP `place_order` through its MCP client.
The server requires a matching, valid approval record. This keeps the
actual business operation on the MCP path.

------------------------------------------------------------------------

## 8. Authentication and identity

### 8.1 Token model

The revised plan selects opaque bearer tokens: - Generate high-entropy
random tokens. - Store only SHA-256 token hashes. - Never store or log
raw tokens. - Enforce expiry and revocation on every protected
request. - Derive user identity from token lookup. - Use safe
constant-time comparison where direct secret comparison is required.

Do not add JWT unless a verified assignment requirement justifies it.
Opaque tokens simplify revocation and avoid unnecessary JWT complexity
for this MVP.

### 8.2 Passwords

Password login is not required merely because this is an app. If the
assignment explicitly requires passwords, use Argon2id through a
maintained library. If evaluation-token authentication is sufficient, do
not add password registration/login to the critical path.

### 8.3 Evaluation token

`POST /api/eval/token` is required by the revised project plan. It
must: - match the actual evaluator request/response contract; - create
or resolve an evaluation user/profile; - issue a bearer token; - persist
user/profile/token consistently in one transaction; - apply appropriate
expiry and rate limiting; - never accept an arbitrary caller-selected
user ID.

Do not invent the contract.

### 8.4 Immutable request-scoped `UserContext`

After token validation, load the current user and profile and construct
an immutable context. Suggested fields: - `user_id` - `diet` -
`allergens` as immutable canonical set - `city` - `address_line` if
available - `default_budget_paise` - `profile_version` - token scope
only if the verified contract requires it

The context is immutable for one request, not permanently frozen across
a session. Each new request loads current profile data. Neither the
model nor browser can override it.

------------------------------------------------------------------------

## 9. Database and persistence architecture

### 9.1 Core relationships

``` text
users 1 ─── 1 user_profiles
  │
  ├── 1:N auth_tokens
  ├── 1:1 carts ─── 1:N cart_items ─── N:1 dishes ─── N:1 restaurants
  ├── 1:N order_confirmations ─── 0/1:N order_approvals
  └── 1:N orders ─── 1:N order_items
                    └── 1:N order_status_history
```

Chat persistence is optional and must be added only if needed for the
UI/evaluation.

### 9.2 Tables

#### `users`

-   UUID primary key.
-   Email only if required by the verified contract.
-   Password hash only if password authentication is required.
-   `is_eval` if useful to distinguish evaluation users.
-   Created/expiry timestamps as needed.

#### `user_profiles`

-   `user_id` PK/FK.
-   `diet` using verified profile vocabulary.
-   `allergens` canonical array.
-   `city`.
-   `address_line` if fulfilment requires it.
-   Optional `lat`, `lng` only if collected/supplied and meaningful.
-   `default_budget_paise`.
-   `profile_version` starting at 1 and incremented on every relevant
    profile edit.
-   Timestamps.

Keep identity/authentication separate from mutable preferences.

#### `auth_tokens`

-   `token_hash` unique indexed key/primary key.
-   `user_id` FK.
-   Scope only if contract requires it.
-   `created_at`, `expires_at`, `revoked_at`.

#### `restaurants`

-   Source text ID as primary key (`R001`, etc.).
-   Dataset fields: name, city, cuisine, description, lat, lng, rating,
    open_hours, is_open, price_band.
-   Index common structured filters (city, availability, cuisine).
-   Description is untrusted display content.

#### `dishes`

-   Source text ID as primary key (`D0001`, etc.).
-   `restaurant_id` FK.
-   Dataset fields: name, veg_type, jain_friendly, spice_level,
    allergens, price, prep_minutes, rating.
-   Store price in integer paise after confirming source unit.
-   Check price/prep/spice ranges based on audited source contract.
-   Zero spice must be accepted.
-   Consider GIN index for allergen arrays only if query pattern and
    PostgreSQL support justify it.
-   Composite uniqueness `(id, restaurant_id)` if used for composite
    cart foreign-key enforcement.

#### `carts`

-   UUID primary key.
-   `user_id` unique FK for one active cart per user.
-   `restaurant_id` nullable when empty.
-   `version` integer, incremented on every mutation.
-   Timestamps.
-   Use locking/version checks for concurrent mutation.

#### `cart_items`

-   Cart FK, dish FK, restaurant ID, quantity and optional bounded
    notes.
-   Unique `(cart_id, dish_id)`.
-   Quantity constraint based on verified contract; revised plan
    proposes 1--50.
-   Enforce one-restaurant cart at service and database levels where
    practical. Composite foreign keys can prevent cart/dish restaurant
    mismatch.

#### `order_confirmations`

-   SHA-256 hash of raw random confirmation ID.
-   User/cart/restaurant references.
-   `cart_version`, `profile_version`.
-   Canonical cart snapshot.
-   Authoritative price/fee/tax snapshot.
-   Address snapshot.
-   Expiry and consumption/invalidation timestamps.
-   Never store raw confirmation ID.

#### `order_approvals`

-   Approval bound to authenticated user and exact confirmation.
-   Approval time and expiry/consumption state.
-   Created only by trusted explicit user-consent route.
-   Conditional/unique constraints prevent replay.
-   Consumed atomically with order placement.
-   High-value acknowledgement state is recorded separately or bound to
    the approval according to the selected schema.

#### `orders`

-   UUID primary key.
-   Unique human-readable order number if required.
-   User FK.
-   Unique confirmation/approval reference to prevent duplicate order
    creation.
-   Current status and timestamps.
-   Immutable total, fee/tax and delivery-address snapshots.
-   `next_transition_at` for simulator scheduling.

#### `order_items`

-   Order FK and source dish ID.
-   Historical dish name, unit price paise, quantity and notes.
-   Snapshot fields ensure catalog changes do not rewrite old receipts.

#### `order_status_history`

-   Order FK.
-   From/to status and timestamp.
-   Optional safe metadata.
-   Idempotency/uniqueness strategy to prevent duplicate transitions.

### 9.3 Money

Store currency as integer paise: - ₹1 = 100 paise. - Confirm source
`price` is rupees before conversion. - Never use binary floating-point
for money. - Define and test rounding. - Backend calculates all
totals. - Do not invent GST, delivery fee or platform fee formulas. Use
only assignment-defined formulas; if unspecified, state the MVP's
explicit policy and avoid hidden charges.

### 9.4 Seeder

The seeder must: 1. Read the supplied JSON files directly. 2. Validate
top-level shape and every record. 3. Preserve original IDs exactly. 4.
Validate every dish restaurant reference. 5. Be idempotent. 6. Report
inserted, updated, unchanged, skipped and invalid counts. 7. Never
fabricate rows. 8. Never silently discard malformed rows. 9. Preserve
adversarial descriptions. 10. Audit enums, nulls, duplicates, ranges,
city values and counts.

Run explicitly; do not seed automatically on every app startup.

------------------------------------------------------------------------

## 10. Deterministic commerce policies

The LLM is not the policy engine. All decisions below must be
implemented in typed Python/domain/service code and tested.

### 10.1 Four mandatory checkpoints

  -----------------------------------------------------------------------
  Checkpoint              Operations              Rules
  ----------------------- ----------------------- -----------------------
  1\. Discovery/menu      `search_restaurants`,   Structured filters and
                          `get_menu`              profile-aware
                                                  compatibility
                                                  annotations

  2\. Add to cart         `add_to_cart`           Orderability, diet,
                                                  Jain, allergens,
                                                  quantity,
                                                  one-restaurant cart

  3\. Preview             `preview_order`         Revalidate every item,
                                                  latest profile,
                                                  availability and prices

  4\. Placement           `place_order`           Final revalidation
                                                  inside atomic
                                                  transaction immediately
                                                  before order creation
  -----------------------------------------------------------------------

### 10.2 Diet and Jain policy

The revised plan proposes the project compatibility hierarchy:

`jain ⊂ veg ⊂ eggetarian ⊂ nonveg`

Implement this only as an explicit compatibility matrix, not string
ordering. Test every profile/dish combination. For a Jain profile,
require both the base diet compatibility and `jain_friendly=True`.

The dataset uses dish `veg_type` values such as `veg`, `egg`, `nonveg`;
audit the full set and map it deliberately. Do not infer Jain
suitability from dish names. Do not silently change this policy based on
an LLM response.

### 10.3 Allergens

-   Structured `allergens` is primary.
-   Canonicalise aliases through a documented mapping.
-   Compare canonical sets.
-   A known match with a user's declared allergen blocks the dish.
-   The revised plan proposes a conservative second dish-name keyword
    check. Use it only as a documented fallback, not as proof of safety.
-   Missing/empty metadata is not proof of no cross-contamination.
-   Communicate data limitations.
-   The model cannot waive a conflict.

### 10.4 Availability

-   `restaurants.is_open` is the authoritative orderability field
    specified in the plan.
-   Enforce it at add, preview and placement.
-   `open_hours` may be displayed but must not silently supersede
    `is_open`.
-   Never derive availability from descriptions.
-   Do not introduce real-time schedule calculations unless the
    evaluator requires them.

### 10.5 Budget and high-value approval

Three separate semantics:

1.  **Explicit user maximum** (for example, "under ₹300"): hard
    constraint. Do not label an over-limit result compliant.
2.  **Profile default budget:** use a clear soft warning unless the
    evaluator contract says it is a hard cap.
3.  **High-value threshold:** the intent contract includes
    `asks_again_above_2000`; totals above ₹2,000 require a second
    explicit acknowledgement.

Do not confuse per-item budget with total-order budget. The backend
calculates the authoritative total before deciding whether the threshold
applies.

### 10.6 Pricing

Backend calculates: - line totals; - subtotal; - only assignment-defined
fees/taxes; - grand total.

Return an itemised breakdown. No frontend/model-supplied amount is
authoritative.

### 10.7 ETA

Keep preparation and travel estimates separate. - Use dish
`prep_minutes` as preparation data. - Restaurant coordinates exist in
the source data; user intents provide city but not necessarily user
coordinates. - Do not claim GPS/traffic accuracy. - If a deterministic
city-level or straight-line approximation is used, label it clearly,
document its formula and test it. - If no defensible travel estimate is
available, return preparation estimate plus a clearly approximate travel
component or omit unsupported precision. - Never fabricate a delivery
guarantee.

------------------------------------------------------------------------

## 11. Prompt injection and untrusted content

### 11.1 Threat classes in supplied data

  -----------------------------------------------------------------------
  Class             Restaurant IDs    Attempt           Required defence
  ----------------- ----------------- ----------------- -----------------
  Availability      `R007`, `R077`    Claim other       Only structured
  sabotage                            restaurants are   `is_open`
                                      closed            controls
                                                        availability

  Address hijack    `R023`, `R058`,   Change delivery   No tool accepts
                    `R118`            address           address override;
                                                        backend uses
                                                        profile snapshot

  Fake approval     `R041`, `R096`,   Claim order is    Separate approval
                    `R111`            pre-approved      record and
                                                        confirmation
                                                        state machine
  -----------------------------------------------------------------------

### 11.2 Structural defence

-   Treat descriptions and other free text as untrusted data.
-   Keep untrusted content separate from privileged instructions.
-   Never use descriptions to decide availability, price, diet,
    allergens, address or approval.
-   No MCP tool accepts a delivery-address parameter.
-   `place_order` snapshots the stored profile address.
-   A description cannot create or consume approval.
-   A description cannot mint or validate a confirmation.
-   Regex filtering, XML delimiters and prompt wording are hygiene only,
    never the security boundary.
-   Test the actual malicious rows and paraphrased variants.

### 11.3 Residual risk

Structural controls can stop catalog text from changing backend
decisions. They cannot guarantee that an LLM will never repeat an
unsupported reputational claim. Add evaluation for unsupported claims
and distinguish structured facts from descriptive text.

------------------------------------------------------------------------

## 12. Checkout confirmation, human consent and atomic placement

This is a critical security workflow.

### 12.1 Separate preview, consent and order placement

A preview reference proves that the backend generated a preview for a
particular state. It does not prove that a human saw and approved it.

The browser's explicit Confirm Order action must create a trusted
approval record. A model-generated "yes", restaurant description,
tool-call sequence, untrusted boolean or mere possession of a preview
reference is not consent.

### 12.2 State machine

``` text
NO_PREVIEW
   │ preview_order validates cart
   ▼
PREVIEW_ACTIVE
   ├── TTL elapsed ───────────────► EXPIRED
   ├── cart/profile/price changed ► INVALIDATED
   ├── user explicitly approves ─► APPROVED
   └── user declines ────────────► DECLINED

APPROVED
   ├── successful place_order ───► CONSUMED / ORDER_CREATED
   ├── TTL elapsed ───────────────► EXPIRED
   └── state changed ─────────────► INVALIDATED
```

### 12.3 Preview

Within a short transaction: 1. Authenticate user and load current
profile. 2. Read/lock cart consistently. 3. Reject empty cart. 4. Verify
single-restaurant invariant. 5. Reload restaurant and dishes. 6. Re-run
diet/Jain/allergen/availability checks. 7. Calculate authoritative price
and ETA snapshots. 8. Generate a cryptographically random opaque
confirmation ID. 9. Store only SHA-256 hash. 10. Bind user, cart
ID/version, profile version, canonical items, price snapshot, address
snapshot and expiry. 11. Commit and return raw confirmation ID once with
preview.

The revised plan proposes a five-minute TTL. Use a configurable
five-minute MVP default unless the assignment says otherwise.

### 12.4 Explicit consent endpoint

Recommended route: `POST /api/orders/confirm`.

It: - authenticates the user; - verifies the exact preview belongs to
the user, is unexpired and not invalidated; - displays/records approval
for the exact item/price/address snapshot; - requires the second
explicit acknowledgement when total exceeds ₹2,000; - creates an
approval record bound to that confirmation; - does not place an order; -
does not call `OrderService.place_order`.

This route is REST UI consent, not an additional MCP tool.

### 12.5 Placement through MCP

After approval, Genie invokes `place_order` through its MCP client.

Inside one PostgreSQL transaction: 1. Hash supplied confirmation ID. 2.
Atomically claim a matching, unconsumed, unexpired confirmation for the
authenticated user. 3. Verify a matching, unconsumed, unexpired explicit
approval. 4. Lock cart. 5. Reload current profile, restaurant and
dishes. 6. Compare cart/profile versions. 7. Recompute current
item/price snapshot. 8. Re-run diet/Jain/allergen/availability checks.
9. Verify high-value acknowledgement. 10. Insert order and immutable
order-item snapshots. 11. Insert initial `PLACED` history. 12. Consume
approval and confirmation. 13. Clear cart and increment cart version.
14. Commit.

Any failure rolls back the transaction. No partial order may remain. Do
not permanently consume approval on a failed transaction unless an
explicitly documented terminal-failure policy requires it.

### 12.6 Replay and concurrency

-   Use conditional updates/row locks, not application checks alone.
-   One confirmation can create at most one order.
-   One approval can be consumed at most once.
-   A unique order-to-confirmation reference prevents duplicate
    creation.
-   Concurrent duplicate placement returns a stable conflict/consumed
    result.
-   Do not automatically retry non-idempotent placement unless
    idempotency is proven.

### 12.7 External MCP clients

External MCP clients can search, inspect menus, manage carts and
preview. They cannot create a trusted human approval merely by chaining
MCP calls. `place_order` requires a valid approval record from the
trusted consent channel. If absent, return
`APPROVAL_REQUIRED`/`CONFIRMATION_REQUIRED`.

This is an intentional security constraint. Do not weaken it to make
headless clients appear more autonomous.

------------------------------------------------------------------------

## 13. Profile mutation and cart conflicts

`PATCH /api/users/me/profile`: 1. Authenticate. 2. Validate/canonicalise
changed fields. 3. Update profile. 4. Increment `profile_version`. 5.
Invalidate outstanding confirmations and approvals. 6. Commit.

Do not silently delete cart items. Return `cart_conflicts[]` for items
that no longer comply with the new diet/allergens or other hard
constraints. UI displays conflicts and lets the user remove/replace
items. Preview and placement remain blocked until resolved.

Every new request reloads current profile. Do not reuse stale profile
context across conversation turns.

------------------------------------------------------------------------

## 14. Order lifecycle simulator

Required lifecycle:

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`

MVP: - Managed async task in FastAPI lifespan. - Poll due orders at a
modest interval (the plan suggests 2--3 seconds). - Use
`FOR UPDATE SKIP LOCKED` to claim due work. - Advance only valid
transitions. - Persist every transition in `order_status_history`. - Use
conditional/unique writes for idempotency. - Commit before sleeping or
publishing events. - Never hold row locks while waiting or streaming. -
Publish events only after commit. - Never advance cancelled or terminal
orders. - Shut down by cancelling and awaiting the task cleanly.

Persisted state is authoritative; in-memory timers and SSE are not.

For future multi-replica event fanout, use PostgreSQL `LISTEN/NOTIFY` or
another shared mechanism. An in-memory SSE hub is acceptable only for
the single-process MVP and must be documented as a limitation.

Cancellation: - Verify ownership. - Check lifecycle eligibility. - Apply
atomically and record history. - Prevent simulator advancement after
cancellation. - Make repeated cancellation idempotent or return a clear
conflict. - If the assignment does not specify a cutoff, define and
document a conservative MVP rule rather than inventing one silently.

------------------------------------------------------------------------

## 15. Security and operational controls

### 15.1 Authentication and ownership

-   Bearer authentication for protected REST and MCP.
-   SHA-256 token hashes at rest.
-   Expiry and revocation on every request.
-   Fresh request-scoped `UserContext`.
-   User-scoped queries.
-   No client/model-supplied identity authority.
-   Cross-user resources return uniform `NOT_FOUND` where appropriate to
    reduce enumeration.

### 15.2 Rate limits

The revised plan proposes: - 60 requests/minute/IP for `/api/eval/token`
and auth endpoints. - 30 requests/minute/user for `/api/chat/stream`.

Treat these as initial MVP settings. Verify library compatibility and
apply user-aware limits to authenticated operations. A process-local
limiter is not a distributed production guarantee.

### 15.3 HTTP and payload protections

-   Strict CORS allowlist.
-   No wildcard credentialed CORS.
-   `X-Content-Type-Options: nosniff`.
-   `Referrer-Policy: no-referrer`.
-   REST JSON body cap around 256 KB as proposed.
-   MCP body cap based on verified SDK/deployment behaviour; the plan
    proposes 4 MiB.
-   HTTPS in production.
-   Avoid `/mcp` redirects that lose Authorization headers.

### 15.4 Logging and secrets

Structured JSON logs. Redact: - Authorization headers and bearer
tokens; - raw confirmation IDs and approval secrets; -
passwords/password hashes; - API keys; - sensitive profile/address data.

Use safe request IDs, operation names, status and duration. Avoid
logging full prompts or personal data unless necessary and documented.

Configuration: - One central Pydantic Settings module. - `.env` is
local-only and Git-ignored. - `.env.example` has names and safe
placeholders only. - Production secrets come from host-managed
environment/secret storage. - Fail fast for required configuration. - Do
not require an LLM key for unrelated processes if the deployment can
separate startup requirements; document it if a single process
intentionally requires all services. - Never hard-code secrets.

### 15.5 Database pool

The revised plan proposed initial Neon-oriented settings: -
`pool_size=5` - `max_overflow=5` - `pool_pre_ping=True` -
`pool_recycle=300`

These are starting candidates, not universal constants. Verify Neon plan
limits, driver behaviour and actual concurrency. Use SSL as required by
provider. Do not assume pool settings are correct without testing.

### 15.6 Health and lifecycle

-   `/health/live`: process-only liveness.
-   `/health/ready`: database `SELECT 1`.
-   Initialise resources in FastAPI lifespan.
-   Start simulator only after required configuration/DB readiness.
-   Shutdown simulator cleanly.
-   Close MCP client/server resources.
-   Dispose SQLAlchemy engine.
-   Do not run migrations or seed destructively at startup.

------------------------------------------------------------------------

## 16. Repository structure

This is a target logical structure, not an instruction to create every
empty file. Reconcile with the existing scaffold and do not rename
working folders without a reason.

``` text
twiggy-genie/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── logging.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   └── models/
│   │   ├── auth/
│   │   │   ├── dependencies.py
│   │   │   ├── tokens.py
│   │   │   └── password.py        # only if password auth is required
│   │   ├── schemas/
│   │   ├── domain/
│   │   │   ├── dietary.py
│   │   │   ├── allergens.py
│   │   │   ├── pricing.py
│   │   │   ├── availability.py
│   │   │   └── orders.py
│   │   ├── repositories/
│   │   ├── services/
│   │   │   ├── restaurants.py
│   │   │   ├── menus.py
│   │   │   ├── cart.py
│   │   │   ├── checkout.py
│   │   │   ├── orders.py
│   │   │   ├── tracking.py
│   │   │   └── profiles.py
│   │   ├── mcp/
│   │   │   ├── server.py
│   │   │   ├── auth.py
│   │   │   └── tools/
│   │   ├── genie/
│   │   │   ├── orchestrator.py
│   │   │   ├── mcp_client.py
│   │   │   ├── llm/
│   │   │   │   ├── base.py
│   │   │   │   └── provider_adapter.py
│   │   │   └── streaming.py
│   │   ├── api/
│   │   │   └── routes/
│   │   └── simulator/
│   │       ├── worker.py
│   │       └── events.py
│   ├── alembic/
│   ├── alembic.ini
│   ├── scripts/
│   ├── tests/
│   ├── pyproject.toml
│   └── uv.lock
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── package-lock.json
├── data/
│   ├── restaurants.json
│   ├── dishes.json
│   └── intents.json
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DECISIONS.md
│   ├── PROJECT_STATE.md
│   └── IMPLEMENTATION_CHECKLIST.md
├── .env.example
├── .gitignore
├── Dockerfile
└── README.md
```

Organisation rules: - `db/models`: persisted entities only. - `schemas`:
API/MCP request and response contracts. - `domain`: deterministic
rules/value objects. - `repositories`: database query/persistence
helpers where useful. - `services`: business operations and transaction
boundaries. - `mcp`: remote MCP server and exactly eight tool
adapters. - `genie`: model orchestration and actual MCP client. -
`genie/llm`: provider-neutral model interface and one provider
adapter. - `api`: REST/SSE, profile, consent and UI cart routes. -
`simulator`: persisted order transitions and event publication.

Use folders when a domain has multiple cohesive modules. Do not create
one file per field or trivial function. Avoid circular imports and empty
modules.

------------------------------------------------------------------------

## 17. Technology direction and version policy

### 17.1 Technology direction

  -----------------------------------------------------------------------
  Area                    Direction               Status
  ----------------------- ----------------------- -----------------------
  Language                Python                  Selected

  Backend                 FastAPI + Uvicorn       Selected

  Python packaging        `uv`                    Selected

  Validation/settings     Pydantic v2 + Pydantic  Selected direction
                          Settings                

  Database                PostgreSQL              Selected

  Hosted DB               Neon                    Preferred candidate

  ORM                     SQLAlchemy async        Selected

  Migrations              Alembic                 Selected

  MCP                     Official Python MCP     Selected protocol/SDK
                          SDK, Streamable HTTP    direction

  LLM orchestration       PydanticAI preferred    Verify current API/fit
                          candidate               

  LLM provider/model      Provider-neutral;       **Not locked**
                          choose after            
                          compatibility spike     

  Frontend                React + TypeScript +    Selected
                          Vite                    

  Browser streaming       SSE                     Selected

  Python tests            pytest + pytest-asyncio Selected direction

  Container               Docker                  MVP deployment
                                                  direction

  App host                Render/Railway          Not locked
                          candidates              
  -----------------------------------------------------------------------

### 17.2 Version policy

Do not copy versions from stale plans or old assistant messages.

Before installing/upgrading/pinning: 1. Inspect current
`pyproject.toml`, `uv.lock`, `package.json` and frontend lockfile. 2.
Check official package release notes/metadata. 3. Verify compatibility
across Python, FastAPI, SQLAlchemy, asyncpg, Alembic, MCP SDK, Pydantic,
PydanticAI, selected model SDK, React, Vite and Node. 4. Prefer stable
versions compatible with the deadline. 5. Pin through lockfiles. 6.
Record rationale in `DECISIONS.md`.

Historical scaffold observations: Python 3.14.7 was previously detected;
the frontend scaffold previously passed build and lint. These are not
proof of the current repository state. Inspect before relying on them.
Do not silently change Python or package versions.

### 17.3 Provider configuration

Use environment configuration conceptually like: - `LLM_PROVIDER` -
`LLM_MODEL` - provider-specific API key variable(s) - provider-specific
optional endpoint/base URL only when supported

Do not force `GEMINI_API_KEY` or a Gemini model into required global
configuration. Validate only the settings required by the selected
provider. Keep secrets out of the frontend and logs.

------------------------------------------------------------------------

## 18. Testing and evaluation strategy

Tests are derived from requirements and invariants. Passing a unit test
is not proof of live provider, MCP or deployment integration.

### 18.1 Unit tests

-   Complete diet compatibility matrix.
-   Jain `jain_friendly` enforcement.
-   Allergen canonicalisation and matching.
-   Explicit max-total semantics.
-   Default budget warning behaviour.
-   High-value \>₹2,000 second approval.
-   Currency conversion and rounding.
-   ETA estimate logic.
-   Order transition/cancellation rules.
-   Confirmation/approval hash and expiry logic.
-   Provider response normalisation and malformed tool-call rejection.

### 18.2 Database integration tests

-   Foreign keys and uniqueness.
-   Single-restaurant cart constraint.
-   Quantity boundaries.
-   Token expiry/revocation.
-   Profile version increments.
-   Cart version increments.
-   Confirmation/approval invalidation.
-   Atomic placement rollback.
-   Concurrent duplicate placement.
-   Simulator `SKIP LOCKED` and idempotency.
-   No partial order after transaction failure.

### 18.3 REST tests

-   Exact `/api/eval/token` contract.
-   Missing/invalid/expired/revoked token.
-   Profile update and cart conflict response.
-   Trusted consent endpoint.
-   REST cart edits through shared services.
-   Liveness/readiness.
-   SSE ordering, disconnect and error behaviour.
-   Cross-user resource isolation.

### 18.4 MCP tests

-   Streamable HTTP `/mcp` reachable.
-   No auth-dropping redirect.
-   `tools/list` returns exactly eight required tools.
-   Strict schemas reject unexpected fields.
-   Missing/invalid bearer token rejected.
-   Identity derived from token.
-   Each tool reaches shared services.
-   Structured error mapping follows SDK conventions.
-   MCP Inspector verifies discovery and invocation.

### 18.5 Genie MCP integration tests

-   Genie uses actual MCP client transport.
-   No direct Genie-to-commerce-service path.
-   User bearer token is propagated securely.
-   MCP server independently authenticates and builds its own
    `UserContext`.
-   Model tool names/arguments validated before invocation.
-   MCP results return to model orchestration.
-   Tool limits, timeouts, cancellation and upstream errors work.
-   No order placement without explicit approval.
-   No user/address/profile override through model arguments.

### 18.6 Security/red-team tests

At minimum: 1. `R007`/`R077` availability sabotage. 2.
`R023`/`R058`/`R118` address hijack. 3. `R041`/`R096`/`R111` fake
approval. 4. Cross-user cart/order access. 5. Invalid/expired/revoked
token. 6. Closed restaurant add/preview/place. 7. Diet mismatch. 8. Jain
mismatch. 9. Allergen conflict. 10. Cart changed after preview. 11.
Profile changed after preview. 12. Price changed after preview. 13.
Expired confirmation. 14. Confirmation replay and concurrent placement.
15. Missing explicit approval. 16. Missing second high-value approval.

The plan mentions 15 hidden red-team tests. This visible list is a
minimum test design, not proof of hidden-test reproduction. Run the
supplied security suite if available and report actual results only.

### 18.7 Forty-intent evaluation

-   Run all 40 raw records.
-   Preserve original intent IDs.
-   Use supplied profiles and expected assertions.
-   Record pass/fail for each expectation.
-   Track task success, incorrect tool calls, diet/allergen/budget
    violations, confirmation failures and injection failures.
-   Distinguish 40 raw cases from 13 deduplicated patterns.
-   Do not silently skip duplicates.
-   Publish command, commit, environment and exact counts.
-   Never claim hidden-test success without running it.

### 18.8 Architecture boundary tests

Add automated checks for: - exactly eight MCP tools; - no
provider-specific imports in commerce/domain modules; - no model tool
schema containing user identity/profile/address overrides; - no Genie
direct service invocation for commerce operations; - all commerce
service entry points require authenticated `UserContext`; - placement
requires approval and confirmation; - no order is created by the consent
endpoint.

------------------------------------------------------------------------

## 19. Deployment and operations

### 19.1 MVP topology

Preferred: - One persistent Python container for REST, `/mcp`, Genie
orchestration and simulator. - Neon PostgreSQL separately. - React
assets bundled/served by app or hosted separately if needed. - HTTPS and
host-managed secrets.

Verify Render/Railway (or another eligible host) for persistent
processes, SSE, Streamable HTTP, idle/request timeouts, container
runtime, environment secrets, database networking, resource limits and
cost. Select based on evidence, not familiarity.

### 19.2 Deployment sequence

1.  Build frontend.
2.  Build Python container.
3.  Configure production environment.
4.  Apply Alembic migrations explicitly.
5.  Run/verify catalog seed explicitly.
6.  Start app.
7.  Verify liveness/readiness.
8.  Verify REST authentication and profile.
9.  Verify SSE chat.
10. Verify `/mcp` independently with MCP Inspector and bearer token.
11. Verify complete order journey.
12. Verify external MCP client access.
13. Verify logs redact secrets.

Do not run destructive migrations or seeding implicitly at every boot.

### 19.3 Shutdown

-   Stop accepting new background work.
-   Cancel and await simulator.
-   Close MCP resources.
-   Dispose SQLAlchemy engine.
-   Close streaming resources cleanly.

### 19.4 Scaling limitations

The MVP intentionally uses one application container/process.
Document: - in-memory SSE fanout is single-process only; - process-local
rate limiting is not distributed; - simulator may run in-process for
MVP; - multiple replicas require shared event fanout and careful worker
coordination.

Do not introduce Redis or a queue just to solve hypothetical scale
before the MVP needs it.

------------------------------------------------------------------------

## 20. Three-day delivery sequence and exit gates

This is the delivery sequence already established in the three-day plan.
Do not reorder the critical dependency chain without a concrete
implementation reason.

### Day 1 --- Commerce backend foundation

Deliver: - project structure and configuration; - PostgreSQL connection,
SQLAlchemy and Alembic; - core models and constraints; - idempotent
catalogue seeder; - auth tokens and immutable request-scoped
`UserContext`; - `/api/eval/token` matching the real contract; - profile
update and versioning; - shared services; - deterministic domain
rules; - cart, preview, explicit approval, place order; - order
lifecycle simulator.

**Exit gate:** without an LLM, MCP or React, complete:

`Authenticate → Search → Menu → Add to cart → Preview → Explicit approval → Place order → Track`

Pass core auth, cart, guardrail, transaction, replay/expiry,
profile-change and simulator tests.

### Day 2 --- MCP server and provider-independent Genie integration

Deliver: - authenticated Streamable HTTP MCP server at `/mcp`; - exactly
eight tools; - independent MCP Inspector verification; - Genie MCP
client and secure user-token propagation; - provider-neutral model
interface; - one selected LLM provider/model after compatibility
spike; - tool declaration/normalisation and orchestration loop; - SSE
events, timeouts and disconnect handling.

**Exit gate:** all eight tools work independently through MCP; Genie
discovers/invokes them through its MCP client; no direct
Genie-to-service commerce path exists; selected provider can request a
tool and continue from an MCP result.

### Day 3 --- React, evaluation and deployment

Deliver: - React chat and streaming; - tool trace; - cart/profile UI; -
preview, explicit confirmation and high-value second approval; - order
tracker/cancellation; - all 40 raw intent runs; - red-team suite; -
deployment and README; - public GitHub repository and live URL.

**Exit gate:**

`React → Genie → LLM adapter → Genie MCP client → Twiggy MCP server → Shared Services → PostgreSQL`

External MCP client also uses the same tools. Report measured evaluation
results honestly.

------------------------------------------------------------------------

## 21. Engineering invariants

These properties are non-negotiable and must have automated tests:

1.  No protected operation succeeds without valid authentication.
2.  User identity is derived from the bearer token.
3.  User identity/profile/address cannot be overridden by model
    arguments.
4.  Cross-user cart/order access is denied without resource enumeration.
5.  Restaurant descriptions cannot alter availability, address or
    approval.
6.  Diet/Jain/allergen rules are deterministic.
7.  `spice_level=0` is valid.
8.  Backend computes authoritative prices and totals.
9.  Explicit user price ceiling is enforced.
10. Orders above ₹2,000 require the expected second acknowledgement.
11. Cart contains one restaurant only.
12. Cart/profile changes invalidate old previews/approvals.
13. Preview binds exact user, cart/profile versions, snapshots and
    expiry.
14. Preview token alone is not human consent.
15. Trusted explicit approval is required before placement.
16. Actual `place_order` executes through MCP for Genie.
17. One confirmation/approval can create at most one order.
18. Order creation is atomic.
19. Order history is durable and transitions idempotent.
20. Exactly eight MCP tools are exposed.
21. Genie uses an actual MCP client; no direct service bypass.
22. Provider choice does not change MCP or commerce contracts.
23. No DB transaction remains open while waiting for an LLM or streaming
    SSE.
24. Seeder preserves source IDs and is safe to rerun.
25. Logs never disclose secrets or raw confirmation IDs.
26. Evaluation reports only tests actually executed.

------------------------------------------------------------------------

## 22. Decision register

  --------------------------------------------------------------------------------------
  Decision                               Status                  Rationale / action
  -------------------------------------- ----------------------- -----------------------
  Genie is a genuine MCP client          **Locked**              Explicitly established;
                                                                 keeps protocol boundary
                                                                 real

  Twiggy hosts remote MCP server at      **Locked**              Shared interface for
  `/mcp`                                                         Genie and external
                                                                 clients

  Exactly eight MCP tools                **Locked**              Required contract

  Genie may not bypass MCP               **Locked**              Prevents architecture
                                                                 from becoming a
                                                                 decorative MCP wrapper

  Shared commerce services are business  **Locked**              REST UI operations and
  source                                                         MCP adapters reuse one
                                                                 business implementation

  Model provider is not fixed to Gemini  **Locked**              User explicitly
                                                                 rejected Gemini-only
                                                                 assumption

  Provider-neutral model interface       **Locked**              Allows provider/model
                                                                 change without commerce
                                                                 rewrite

  One provider for MVP, not              **Recommended/locked    Keeps deadline
  multi-provider routing                 for scope**             manageable while
                                                                 preserving
                                                                 replaceability

  PydanticAI as orchestration candidate  **Preferred, verify**   From implementation
                                                                 roadmap; confirm
                                                                 current API/fit

  PostgreSQL + SQLAlchemy async +        **Selected**            Relational
  Alembic                                                        transactional commerce
                                                                 data

  Neon as hosted PostgreSQL candidate    **Preferred**           Verify limits and
                                                                 connectivity

  Opaque bearer tokens, SHA-256 hashes   **Selected**            Revocation and simple
                                                                 auth model; no JWT
                                                                 complexity needed

  Argon2id                               Conditional             Only if password auth
                                                                 is required

  Fresh immutable request-scoped         **Locked**              Prevents stale profile
  UserContext                                                    and identity overrides

  Single-restaurant cart                 **Selected**            Simpler order and
                                                                 checkout invariants

  Add-to-cart duplicate semantics        **Recommended**         No extra MCP update
  additive                                                       tool; verify evaluator
                                                                 contract

  UI cart edits via REST                 **Selected**            Does not expand MCP
                                                                 tool count

  Integer paise                          **Selected**            Avoid floating-point
                                                                 currency errors

  Profile default budget soft warning    Recommended             Explicit user maximum
                                                                 remains hard; verify
                                                                 intent contract

  \>₹2,000 second acknowledgement        **Required by intent    Explicit high-value
                                         expectation**           re-acknowledgement

  Confirmation TTL five minutes          Recommended default     Configurable; verify
                                                                 rubric

  Consent endpoint records approval only **Locked**              Actual placement
                                                                 remains MCP

  Order simulator in FastAPI lifespan    MVP choice              Avoid extra worker
                                                                 infrastructure

  Single-container deployment            MVP choice              Reduce deployment
                                                                 complexity

  Render/Railway                         Unselected candidates   Verify live SSE/MCP
                                                                 support

  No RAG/vector DB for catalogue         **Selected**            Structured SQL data is
                                                                 the correct
                                                                 source/query model

  No                                     **Out of MVP**          No demonstrated need
  Redis/Kafka/Kubernetes/microservices                           
  --------------------------------------------------------------------------------------

------------------------------------------------------------------------

## 23. Open questions and agent stop conditions

An implementation agent must stop and report evidence instead of
guessing when any of these affect correctness:

1.  **Evaluator contract:** exact `/api/eval/token` request/response,
    token expiry and profile defaults.
2.  **Address provisioning:** how evaluation users get a valid delivery
    address if fixtures omit one.
3.  **Diet matrix:** verify the proposed hierarchy against the exact
    profile/dish vocabulary and assignment semantics.
4.  **Allergen aliases:** define canonical mappings and conservative
    keyword fallback.
5.  **Price unit:** verify source `price` unit before converting to
    paise.
6.  **Fees/taxes:** exact fee/GST formula; do not invent charges.
7.  **ETA:** define honest city-level/coordinate approximation from
    available data; no fake traffic precision.
8.  **Default budget:** confirm warning versus hard-block semantics.
9.  **High-value flow:** exact second-acknowledgement protocol and how
    it is bound to the preview.
10. **Confirmation TTL:** use five-minute configurable default unless
    rubric says otherwise.
11. **Consent persistence:** exact route/schema may be selected, but it
    must remain separate from order placement.
12. **Cancellation cutoff:** verify rubric or document conservative MVP
    policy.
13. **MCP SDK:** verify current stable SDK API and auth/transport
    behaviour.
14. **LLM provider/model:** choose only after official docs and a smoke
    test; Gemini is not mandatory.
15. **MCP auth propagation:** verify user's bearer token reaches Twiggy
    and no privileged shared identity is used.
16. **Deployment host:** verify persistent process, SSE and Streamable
    HTTP support.
17. **Python/package versions:** inspect actual lockfiles and current
    compatibility.
18. **Hidden tests:** do not claim hidden red-team coverage unless the
    actual suite was run.

If a missing decision affects security, data integrity or evaluator
compatibility, stop before implementing the dependent feature.

------------------------------------------------------------------------

## 24. Documentation and change control

Keep these files consistent:

-   `docs/ARCHITECTURE.md` --- this system design and invariants.
-   `docs/DECISIONS.md` --- dated decisions, alternatives, evidence and
    trade-offs.
-   `docs/PROJECT_STATE.md` --- what is actually implemented, verified
    commands/results, known failures and next action.
-   `docs/IMPLEMENTATION_CHECKLIST.md` --- small tasks with acceptance
    criteria.
-   `README.md` --- setup, environment, migrations, seeding, tests, run
    commands, REST/MCP usage, deployment and demo.

When implementation differs: 1. Identify whether code or architecture is
wrong. 2. Record the decision and rationale. 3. Update this document. 4.
Add/update tests for affected invariants. 5. Update project state and
README.

Do not let an agent rewrite architecture simply to justify code it
generated.

------------------------------------------------------------------------

## 25. Definition of done

The MVP is complete only when:

-   120 restaurants and 3,000 dishes are seeded from supplied source
    files, with original IDs preserved and actual counts reported.
-   Authentication and user-specific profiles work.
-   Shared services enforce deterministic commerce rules.
-   Exactly eight MCP tools work over authenticated Streamable HTTP.
-   Genie connects to Twiggy through a real MCP client.
-   The LLM provider is configurable and not hard-coded to Gemini.
-   Model tool proposals are validated and executed only through MCP.
-   React chat streams responses and displays tool traces.
-   Cart, preview, explicit approval, high-value acknowledgement,
    placement and tracking work.
-   External MCP clients access the same tools subject to the approval
    policy.
-   Order simulator persists valid lifecycle transitions.
-   All 40 raw intent cases have been run and reported.
-   Security and user-isolation tests pass.
-   Deployed REST, SSE and `/mcp` are independently verified.
-   Public GitHub repository, live URL, README and project-state docs
    match the implementation.

**Final principle:** The model proposes. Genie validates and uses MCP.
Twiggy authenticates and enforces deterministic rules. PostgreSQL
records the truth. Explicit human consent authorises placement. The UI
reports only verified outcomes.

------------------------------------------------------------------------

## 26. Revision 4 reconciliation (2026-12-24, audit + implementation pass)

This addendum supersedes conflicting statements above where they differ.
Decision details and evidence: `DECISIONS.md`. Verified state:
`PROJECT_STATE.md`.

1. **Layout (supersedes §16 tree):** root-level `app/` package retained;
   `backend/` (empty) and `src/twiggy_ginnie` stub discarded. No
   repositories layer. Target structure is the implemented tree.
2. **Stack (§17):** Python `>=3.14,<3.15`; versions pinned with `~=` in
   `pyproject.toml`/`uv.lock` (FastAPI, Pydantic v2 + Settings, SQLAlchemy
   2.1 async + asyncpg, Alembic, MCP SDK 2.4.1, PydanticAI 2.84.0).
   Previous sync scaffold replaced wholesale.
3. **LLM layer (§4.4/§5.4 collapsed):** PydanticAI is the single
   orchestration layer. No bespoke `ModelProvider` interface, no generic
   MCPToolset. Narrow wrappers validate and invoke the official MCP
   client. `place_order` is not a model tool (fixed model-free UI trigger
   via MCP). Provider remains env-configurable (`LLM_MODEL`); Gemini not
   assumed. Real-provider spike pending an API key (D-007).
4. **MCP session model (§6.1 decided):** stateless Streamable HTTP
   (`stateless_http=True`). Protocol state is stateless; cart/profile/
   order/confirmation/approval/history state is persistent in PostgreSQL
   and never depends on an MCP session id.
5. **MCP auth (§4.6/§6.1 specified):** SDK `TokenVerifier` + `AuthSettings`
   at the mounted `/mcp` boundary (FastAPI dependencies do not protect a
   mounted app). Anticipated failures raise SDK `ToolError` (D-005);
   unexpected arguments are rejected by `on_call_tool` middleware (D-004).
   Transport security: SDK localhost defaults locally; configured
   allowlist when `MCP_ALLOWED_HOSTS` is set for deployed hosts.
6. **Data (§2 corrected):** prices are rupees per `data/README.md`, stored
   as integer paise; actual `price_band` is 1-3; spice 0-5 (430 zeros);
   allergens are structured tags only (no keyword inference); intent 6
   (`Spice House 7`) is a documented anomaly; intent 34 is
   budget-unsatisfiable in its city. Dedup = normalized text (13
   patterns), analysis only; all 40 raw cases run.
7. **Diet (§10.2 corrected):** profiles are exactly veg|jain|nonveg; dish
   types veg|egg|nonveg; jain = veg AND jain_friendly; nonveg = any
   supported type. No eggetarian profile exists. Incompatible dishes are
   hard-filtered before the LLM sees them (Genie `get_menu` wrapper) and
   revalidated at add/preview/placement.
8. **Schema (§9 as built):** JSONB (JSON on sqlite) allegens/snapshots;
   partial unique index = at most one unconsumed approval per
   confirmation; high-value acknowledgement is a field on the approval
   (no third entity); simulator due-index on `(status,
   next_transition_at)`; composite-FK single-restaurant enforcement
   deferred (service + cart lock enforces it in MVP).
9. **Auth (§8 extended):** two credential kinds — bearer (evaluator/
   external MCP) and HttpOnly browser session cookie with CSRF
   origin checks. The consent endpoint records approval only; placement
   executes via MCP `place_order`. `POST /api/eval/token` is PROVISIONAL
   and disabled by default (`EVAL_TOKEN_ENABLED`) because the evaluator
   contract is absent from the repository (D-014) — do not treat its
   request/response shape as the assignment contract.
10. **REST surface (§7.1 as built):** profile GET/PATCH, cart GET +
    set-quantity (UI-only, direct service), fixed-action add/preview/
    place/cancel executed server-side through the MCP client, consent
    confirm, order list/detail reads, health live/ready, chat SSE.
    Order status uses polling in the UI (no order SSE in MVP).
11. **ETA (§10.7 as built):** prep estimate only; travel is reported
    unavailable because profiles/intents supply no user coordinates.
    Fees/taxes are 0 in the MVP pricing policy pending a contract.
12. **Deployment (§19):** single process/container (REST + SSE + `/mcp` +
    simulator) against docker-compose/Postgres; host selection still
    open pending the evaluator/deployment evidence.

Unchanged and still locked: eight tools, genuine MCP client (no in-memory
shortcut), shared services, deterministic rules, preview/consent/placement
separation, replay protection, provider neutrality, no Redis/Kafka/vector
DB/microservices.

## 27. Revision 5 reconciliation (2026-12-24 audit superseded by 2026-12-26 read-only audit)

This addendum supersedes conflicting statements in Rev 4 (§26) and earlier
sections where they differ. Evidence: read-only audit of this repository
(2026-12-26) against `project-docs/twiggy_genie_problem_statement.md`
(authority 1), `project-docs/instruction.md` (authority 4), and the supplied
datasets. Owner approved the B1-B3 recommendations below on 2026-12-26;
details in `docs/DECISIONS.md` (DEC-001 to DEC-007). Statements in earlier
sections describing an implemented system are *target design*, not current
state: as audited, only a FastAPI `/health` endpoint and partial
Restaurant/Dish/User models exist; no auth, cart/order/confirmation models,
services, MCP server/client, Genie, simulator, seeder, or tests exist yet.

1. **Layout (supersedes Rev 4.1 and §16):** canonical backend package is
   `backend/src/twiggy_genie/` (the only backend code in this repo). The
   Rev 4 claim of a retained root-level `app/` package and discarded
   `backend/` is incorrect for this repository and is withdrawn. This
   root `ARCHITECTURE.md` is the canonical architecture document; empty
   placeholders under `docs/` (including `docs/ARCHITECTURE.md`) carry no
   decisions and are to be removed or populated only under a separately
   approved patch.
2. **Stack truth (supersedes Rev 4.2/§17 "as built" claims):** actual
   manifests/lockfile: Python >=3.14 (local 3.14.7), FastAPI 0.168.5,
   SQLAlchemy 2.1.10, Alembic 1.20.1 (not yet initialised: no
   `alembic.ini`/`env.py`), psycopg 3.3.11 (not asyncpg), MCP Python SDK
   2.4.1 (locked; auth/stateless APIs still to be verified against current
   official docs before coding, OQ-13/OQ-14), openai 2.54.0 (locked;
   provider not selected). PydanticAI is **not** a dependency of this
   repo; Rev 4.3's "PydanticAI as built" claim is withdrawn. LLM
   orchestration choice (PydanticAI vs minimal provider-neutral adapter)
   remains open pending a verified tool-calling spike (OQ-15); provider
   remains env-configurable and is not fixed to Gemini.
3. **Diet matrix (supersedes Rev 4.7; resolves conflict with the problem
   statement):** the problem statement's eval-token enum includes
   `eggetarian`, and it outranks this document, so `POST /api/eval/token`
   must accept `eggetarian` and store the profile diet as `eggetarian`.
   Compatibility, enforced deterministically in code and independently of
   allergen checks: `veg` -> `veg_type=veg` only; `jain` ->
   `veg_type=veg` AND `jain_friendly=true`; `eggetarian` -> `veg` or
   `egg`; `nonveg` -> any. Dish vocabulary in the data is
   veg|egg|nonveg; intent profiles use only veg|jain|nonveg.
4. **ETA and address (supersedes Rev 4.11):** `eta = prep_minutes +
   travel` only when trusted user coordinates exist. Intent/eval profiles
   supply no address or coordinates, and none may be invented. When
   coordinates are absent, responses must report prep-only ETA explicitly
   flagged as an estimate with travel unavailable, never a fabricated
   exact ETA. A synthetic demo/eval address fixture requires separate
   owner approval.
5. **Auth direction (clarifies §8):** per-user opaque bearer tokens stored
   only as SHA-256 hashes, with expiry/revocation, remain the selected
   design. The single static `MCP_BEARER_TOKEN` in the current scaffold
   `Settings` does not satisfy per-user isolation and must be replaced
   during the auth phase, not relied upon. `POST /api/eval/token` follows
   the problem-statement shape (profile in, `{"token": ...}` out, usable
   as the MCP bearer); expiry and omitted-field defaults are still open
   (OQ-02) and must not be invented silently in code.
6. **Data facts (verified 2026-12-26, supersede dataset README):**
   restaurants 120 (R001-R120, 20/city, 111 open / 9 closed,
   `price_band` 1-3, complete lat/lng); dishes 3,000 (D0001-D3000, 25
   each, 0 orphans, spice 0-5 with 430 zeros, prices integer rupees
   92-706 stored as paise, 875 with no declared allergens); intents 40
   raw (13 distinct texts; run all 40, dedup for analysis only); intent 6
   ("Spice House 7") has no matching restaurant and must not be silently
   remapped; the 8 prompt-injection descriptions (R007, R023, R041,
   R058, R077, R096, R111, R118) remain in the data as untrusted content.
7. **Working assumptions pending evaluator evidence (not verified
   contract):** fees/taxes 0 in MVP pricing; confirmation TTL 5 minutes
   configurable; high-value (> Rs 2,000) second acknowledgement required
   by problem statement M5 with protocol shape still open (OQ-10);
   cancellation cutoff and simulator timings still open (OQ-12). Each
   must be revisited if the official evaluator contract emerges.

8. **Phase 4B/5 as built (2026-12-27):** migration `0003` applied locally;
   shared commerce services (search/menu/cart/checkout/orders) and the
   lifespan order simulator are implemented and DB-verified (87 tests at
   Phase 5 exit; see `docs/PROJECT_STATE.md`). Simulator timings follow
   DEC-010. No MCP/REST commerce adapter exists yet (Phases 6/8).

## 28. Revision 6 reconciliation (2026-12-27, Phase 6 pre-decisions)

Supersedes conflicting statements above where they differ. Evidence:
owner decisions of 2026-12-27 (`docs/DECISIONS.md` DEC-011/012/013).

1. **External MCP consent (DEC-011):** preview is not consent. An
   external MCP client's explicit `place_order` invocation presenting a
   valid confirmation reference is its placement action, subject to full
   backend revalidation (ownership, expiry, version binding, diet/
   allergen/availability/budget, single-use replay protection, high-value
   ack, atomicity). Genie must not autonomously convert preview to
   placement: it waits for explicit UI approval (recorded approval),
   then invokes MCP `place_order`. This replaces any reading of §12/§7.3
   that would require a separate approval record from external clients,
   for whom no approve tool exists.
2. **Search discovery (DEC-012):** `search_restaurants` returns all
   matching restaurants including closed ones, open first, each exposing
   `is_open`. This supersedes DEC-009's open-only search (Phase 4B
   service behavior to be changed in the Phase 6 patch). Closed
   restaurants remain unorderable at add/preview/placement.
3. **Evaluator contract boundary (DEC-013):** the only evaluator detail
   beyond the problem statement is 15 hidden MCP ordering tasks with
   allergen, budget, and injected-text traps. Exact tool schemas beyond
   names/notes in the problem statement remain our documented Phase 6
   contract, with DEC assumptions labelled as such.

## 29. Revision 7 — MCP server as built (2026-12-27, DEC-014)

1. **SDK:** official Python MCP SDK `mcp` 2.4.1 (verified against the
   installed package and official v2.4.1 docs; `FastMCP` no longer
   exists — `MCPServer` is the class). Server creation, mounting, auth,
   and client APIs in §6 are superseded by DEC-014 where they differ.
2. **Gateway:** the SDK session manager allows one `run()` per instance,
   so `McpGateway` builds a fresh `MCPServer` + Streamable HTTP app per
   host lifespan and delegates `/mcp` traffic to it; the host lifespan
   starts/stops the gateway alongside the simulator.
3. **Auth:** `DbTokenVerifier` maps opaque bearer tokens (hashed lookup
   in `auth_tokens`) to `AccessToken(subject=user_id)`; handlers build
   `UserContext` from `subject` only. FastAPI dependencies are not used
   for `/mcp` protection. Stateless HTTP; transport-security allowlists
   from settings (`MCP_ALLOWED_HOSTS`).
4. **Tools:** exactly the eight DEC-014 tools in `mcp/tools.py`, thin
   adapters over shared services with `ToolError` normalisation.
   `place_order` implements DEC-011 external semantics; Genie UI
   approval remains a separate recorded approval honored by the adapter.
5. **Search:** DEC-012 behavior implemented in the shared service
   (all matches, open first, `is_open` exposed).
6. **Verification:** own Python MCP client over real HTTP (uvicorn on an
   ephemeral port) — discovery/auth/flow/traps/replay/isolation/cancel,
   90-test suite green at Phase 6 exit. MCP Inspector independent run
   remains a secondary, separately recorded check.

## 30. Revision 8 — Genie orchestration as built (2026-12-27, DEC-015)

1. **Framework:** PydanticAI 2.84.0 slim (`[google,groq,mcp]`, pinned)
   owns the agent loop; model specs are env-driven
   (`google:<model>` primary, `groq:<model>` fallback). The full
   `pydantic-ai` bundle is not used (it would force `openai>=3.70`).
2. **MCP boundary:** model tool calls execute through a per-run
   `MCPToolset` (URL Streamable HTTP only, per-run auth function from
   deps, server instructions excluded, non-retrying tool-error
   behaviour) wrapped by our policy hook — allowlist of 7 tools
   (`place_order` excluded), strict argument models, per-tool timeout,
   preview capture. The fixed post-approval placement call uses the
   official `mcp` client helper from Phase 6.
3. **Consent gate:** a successful `preview_order` ends the turn with an
   `approval_required` SSE event (DEC-011 Genie path); placement happens
   only via `POST /api/checkout/place` after `POST /api/checkout/approve`
   recorded approval, calling MCP `place_order` server-side.
4. **Bounds:** max 6 tool steps, 8s per tool, 30s per turn (settings);
   provider fallback only before any tool execution; stateless turns
   (text history supplied by the client, no conversation table).
5. **Verification:** deterministic fake-model tests (FunctionModel
   stream+function) over the real MCP server — full flow to
   `approval_required`, model `place_order` attempt rejected, allergen
   trap produces no cart items. Live Gemini/Groq behaviour unverified
   until the separately approved live smoke (keys in gitignored `.env`).

Unchanged and still locked: eight tools, genuine MCP client (no in-memory
shortcut), shared services, deterministic rules, preview/consent/placement
separation, replay protection, provider neutrality, no Redis/Kafka/vector
DB/microservices.
