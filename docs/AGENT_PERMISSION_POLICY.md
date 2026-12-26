# Agent Permission Policy — Twiggy + Genie

How human approval is enforced for AI coding agents in this repository.
Prompt instructions complement tool-level permissions; they never
replace them.

## Tool-level policy (`opencode.jsonc`, project)

- Default action for anything unmatched: **ask**.
- Read-only investigation (`read`, `glob`, `grep`, `question`): allowed,
  except secret-shaped paths (`*.env`, `*.pem`, `*.key`, `*credentials*`,
  `*secret*`): **denied**; `*.env.example` allowed.
- Modifications (`edit` covering edit/write/patch): **ask** every time.
- Terminal (`shell`): **ask** every time.
- External-directory access: **ask**.
- Skills and webfetch: **ask**. Built-in websearch: **deny** in the
  committed version — use SearXNG MCP tools instead (cheaper; see
  global agent instructions).
- Subagents: **ask** by default; `DocsExplorer` (`.opencode/agents/`,
  documentation lookup only: read/glob/grep/webfetch/Context7/SearXNG)
  is explicitly **allowed** (owner-approved 2026-12-27, Option 1).
- MCP tool actions not listed above fall through to the default `ask`
  unless separately allowed.

> Known working-tree regression (2026-12-27): the owner's local edits
> to `opencode.jsonc` dropped the searxng/context7 allows, the
> edit-secret denies, and the websearch deny present in Commit #1
> (`571ca43`). Only the subagent update + broken instructions-path fix
> were applied on top. Restoring the Commit #1 permission set is a
> separate proposed patch — do not silently revert the owner's file.

## Human approval protocol (instruction §2, controlled prompt §6)

- Every modification (edit/create/delete/move, installs, lockfiles,
  migrations, seeding, env/secrets, commits, pushes, deploys, external
  services) needs explicit, scoped approval **before** it happens.
- Valid forms: `APPROVE READ-ONLY AUDIT`, `APPROVE PATCH: <files/task>`,
  `APPROVE RUN TESTS: <command/env>`, `APPROVE MIGRATION: <database>`,
  `APPROVE SEED: <database>`, `APPROVE COMMIT: <exact message + files>`,
  `APPROVE PUSH: <branch/remote>`, `APPROVE DEPLOY: <provider/env>`.
- Invalid as approval: "next", "continue", "looks good", silence.
  (`next` means: present the next proposal.)
- Approval is scoped to one work unit/file set/command; it never
  carries over. Commit approval does not authorise push; migration
  approval does not authorise seeding.
- If permission is ambiguous, stop and ask one clarifying question.

## Commits

- Commit **after every phase**, only via: status + staged diff shown,
  exact message/files proposed, `APPROVE COMMIT` received, staged set
  re-verified (no secrets/generated files), then commit and report hash.
- Commit #1: `571ca43` (Phases 0–5, 105 files, approved scope excluding
  `project-docs/references/` and the stray `db/models/Untitled`).
- Pushes and public-repo creation are separate approvals, never bundled.

## Limitations (honest)

- Prompt text alone guarantees nothing; enforcement is the OpenCode
  permission rules above plus the human approving prompts in the UI.
- `shell ask` is the only gate covering git/deploy commands — there is
  no dedicated deploy tool gate in the installed version.
- Global config (`~/.config/opencode/`) also applies and may allow some
  patterns the project asks about; merged order is last-match-wins per
  source, so project rules above are the intended stricter baseline for
  this repo. Secret files remain denied at project level regardless.
