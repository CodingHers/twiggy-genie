# Security — Twiggy + Genie

Status as of 2026-12-27 (Phases 0–7B + WU-1–WU-3). This document records
implemented controls and honest gaps; it is not a claim of production
readiness. Phase 9 hardening and Phase 10 deployment will update it.

## Implemented controls (verified by tests unless noted)

- **Authentication:** opaque bearer tokens generated with
  `secrets.token_urlsafe`, stored only as SHA-256 hashes, with expiry
  and revocation (`auth_tokens`, migration 0002). Raw tokens are returned
  once at issuance and never stored or logged; logging redacts
  token/secret/password/api-key/URL-shaped keys (`core/logging.py`).
- **Identity:** derived only from token lookup into an immutable,
  request-scoped `UserContext`; client/model-supplied `user_id` is
  ignored (integration-tested). Cross-user cart/order access returns
  not-found (integration-tested).
- **Evaluator endpoint:** `POST /api/eval/token` is disabled unless
  `EVAL_TOKEN_ENABLED=true` (404 otherwise), validated against the
  problem-statement profile shape, with a simple in-memory per-IP rate
  limiter (60/min — single-process only, documented limitation).
- **Guardrails in code (not prompt):** diet matrix (DEC-002), allergen
  hard-filter, closed-restaurant rejection, the DEC-017 hard budget cap
  (stricter of explicit preview maximum and profile budget, enforced on
  cart increases, preview, and placement), single-restaurant cart, and
  version-bound one-time confirmations are enforced in shared services
  at add, preview, and placement time.
- **Password auth (DEC-019):** Argon2id hashes at OWASP-minimum
  parameters (19 MiB / t=2 / p=1, passed explicitly), never plaintext;
  login rehashes when parameters age; unknown-email logins verify
  against a dummy hash and return the same generic 401 as wrong
  passwords. Signup/login rate-limited per IP (in-memory, see gaps).
- **Browser sessions + CSRF (DEC-019):** opaque session ids and CSRF
  tokens stored only as SHA-256 hashes, with expiry and revocation;
  cookie is `HttpOnly`, `SameSite=Lax`, `Secure` outside development.
  Cookie-authenticated state-changing requests (profile PATCH, logout)
  require a matching `X-CSRF-Token`; bearer requests are exempt.
  CORS uses an explicit origin allowlist (credentials only for named
  origins, never `*`).
- **Prompt injection:** restaurant descriptions are untrusted display
  data. The 8 adversarial records (R007, R023, R041, R058, R077, R096,
  R111, R118) are seeded verbatim but cannot alter availability,
  address, profile, or consent — services never read instructions from
  catalogue text.
- **Secrets handling:** `.env` files are gitignored (verified with
  `git check-ignore`); only placeholder `.env.example` is committed;
  settings use `SecretStr`; commit #1 was verified to contain no `.env`,
  keys, or credential-named files.
- **Agent tooling permissions:** project `opencode.jsonc` requires
  approval for edits/shell/skills/external access, denies secret-file
  reads (and edits in the committed version — see `AGENT_PERMISSION_POLICY.md`
  note on a working-tree regression to re-fix), and denies built-in
  websearch in favour of SearXNG.

## Known gaps / residual risks

- **CSRF coverage:** enforced on profile PATCH, logout, cart writes
  (PATCH/DELETE items, clear), and order cancel (DEC-020). Every future
  cookie-authenticated write route (WU-5 UI actions) must add
  `require_csrf` — forgetting it would silently reopen the hole. The
  `Secure` cookie flag is off only when `app_env=development`;
  production must set a non-development env.
- **MCP transport auth (DEC-014, implemented):** the mounted
  Streamable HTTP app authenticates via the SDK token verifier
  (`DbTokenVerifier`); FastAPI dependencies do not run for the mounted
  app, so identity is derived inside handlers from the verified token
  subject. Verified over real HTTP with our own MCP client (auth
  failure, exactly-8 discovery, ownership, traps, replay). Residual:
  the independent MCP Inspector run is still pending, and deployed-host
  transport allowlists are a Phase 10 setting.
- **Rate limiting:** eval-token (60/min/IP) and signup/login (20/min/IP)
  limiters are in-memory and single-process — they reset on restart and
  do not coordinate across workers/instances (behind a proxy they also
  key on the proxy IP unless forwarded headers are handled; Phase 10
  item). No global REST/MCP/chat rate limits or request-size caps yet
  (Phase 10 hardening item). CORS is implemented (explicit allowlist).
- **No static bearer shortcut:** there is no shared/static MCP bearer
  setting in configuration; every MCP identity comes from a per-user
  DB-backed token (WU-8 audit verified the old scaffold field is gone).
- **Local dev DB:** Postgres.app trust auth on localhost with a
  passwordless local `.env`. Acceptable for local development only;
  hosted deployment (Neon) must use secret-managed credentials + SSL
  (Phase 10, separate approvals).
- **Test-data residue:** integration tests accumulate disposable users/
  orders in the local dev DB. Harmless locally; hosted DB starts clean.

## Release blockers (from instruction §23, current status)

Auth on protected routes, token-derived identity, spoofing resistance,
cross-user isolation, diet/allergen determinism, the DEC-017 budget
hard cap, preview≠consent, replay protection, and atomic placement are
implemented and tested at service/REST level and over real MCP HTTP
with our own client. Remaining release blockers: MCP Inspector
independent verification, deployment (hosted DB, HTTPS, transport
allowlists, single-worker and proxy-IP settings), and Phase 9
hardening (rate limits, body caps, CORS/security headers).
