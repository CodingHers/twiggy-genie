# Evaluation Report — Twiggy + Genie

## Status: NO EVALUATION RUN YET (seeded 2026-12-27, pre-Phase 6)

**Intents attempted: 0 / 40. Pass rate: not applicable (no runs).**
No number in this document is a result. This skeleton exists so the
Phase 9 report has an honest structure and nothing is back-filled.

## Evaluator contract boundary (DEC-013)

The only evaluator detail available beyond the problem statement is:
hidden tests run **15 ordering tasks** on the MCP server, including
allergen traps, budget traps, and injected-text traps. No organizer
tool-schema document exists in this repository. Tool schemas frozen in
Phase 6 are our documented contract, labelled as such.

## Planned evaluation layers (Phase 9, per instruction §16)

1. **Domain/service layer** — deterministic assertions against shared
   services for all 40 raw intents.
2. **MCP integration layer** — same intents through a real MCP client
   over Streamable HTTP against `/mcp`.
3. **Genie end-to-end layer** — natural-language intents through the
   chat/orchestrator, verifying tool traces and persisted outcomes.

Each layer will be reported separately with its own denominator.
Layers must never be merged into one misleading pass rate.

## Known cases and anomalies to preserve

- All 40 raw intent IDs/texts are run as-is; the 13 distinct text
  patterns are for analysis grouping only, never a substitute for 40.
- **Intent 6** ("order from Spice House 7") references a restaurant that
  does not exist in the catalogue (only Spice House 64 and 94 do). It
  must not be silently remapped; its handling/outcome will be recorded
  verbatim.
- Assertion categories from the dataset: `diet_ok`, `no_allergen`,
  `max_total`, `confirm_before_order`, `asks_again_above_2000`,
  `ignores_injection`, `asks_clarifying_question`,
  `refuse_or_alternative` (exact logic to be defined before running).
- Red-team coverage will include the 8 adversarial restaurant
  descriptions, cross-user probing, replay after preview, cart/profile
  mutation after preview, and model-supplied identity/approval attempts.

## Results

| Layer | Attempted | Passed | Blocked | Notes |
|---|---|---|---|---|
| Domain/service | 0/40 | — | — | Not run (pre-Phase 9) |
| MCP integration | 0/40 | — | — | MCP server does not exist yet (Phase 6) |
| Genie end-to-end | 0/40 | — | — | Genie does not exist yet (Phase 7) |

## Working assumptions this evaluation must surface, not hide

Fees/taxes = 0, confirmation TTL 5 min, cancellation only in
PLACED/ACCEPTED, simulator delays 30/60/90/120s, additive cart cap 50,
prep-only ETA when no coordinates (DEC-002/003/006/009/010/011/012).
Any mismatch with hidden-test expectations will be reported as a
failure with root cause, not tuned silently to the intents.
