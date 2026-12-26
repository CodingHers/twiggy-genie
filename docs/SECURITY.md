# Security — Twiggy + Genie

Status as of 2026-12-27 (Phases 0–5). This document records implemented
controls and honest gaps; it is not a claim of production readiness.
Phase 6 (MCP transport auth) and Phase 9 (hardening) will update it.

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
  hard-filter, closed-restaurant rejection, budget/max-total checks,
  single-restaurant cart, and version-bound one-time confirmations are
  enforced in shared services at add, preview, and placement time.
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

- **Password authentication:** deferred (DEC-008). Signup/login in the
  M1 sense does not exist yet; browser session + CSRF design is Phase 3C/8.
- **MCP transport auth (Phase 6, unverified):** how the installed MCP
  SDK 2.4.1 authenticates Streamable HTTP (token verifier vs FastAPI
  dependencies on a mounted app) is not yet verified against official
  docs. No MCP endpoint exists yet, so there is no exposed risk today —
  and no claim of protection until verified and tested over real HTTP.
- **Rate limiting:** only the eval endpoint, in-memory/single-process.
  No login/MCP/REST rate limits, request-size limits, or CORS policy yet
  (CORS lands with the frontend in Phase 8; hardening in Phase 9).
- **Static scaffold setting:** `mcp_bearer_token` remains in settings
  (unused; removal pending a cleanup patch) — it must not evolve into a
  shared-credential shortcut.
- **Local dev DB:** Postgres.app trust auth on localhost with a
  passwordless local `.env`. Acceptable for local development only;
  hosted deployment (Neon) must use secret-managed credentials + SSL
  (Phase 10, separate approvals).
- **Test-data residue:** integration tests accumulate disposable users/
  orders in the local dev DB. Harmless locally; hosted DB starts clean.

## Release blockers (from instruction §23, current status)

Auth on protected routes, token-derived identity, spoofing resistance,
cross-user isolation, diet/allergen determinism, preview≠consent,
replay protection, and atomic placement are implemented and tested at
service/REST level. MCP-level equivalents (auth success/failure,
ownership, replay over HTTP) are Phase 6 exit criteria and release
blockers until proven with a real MCP client.
