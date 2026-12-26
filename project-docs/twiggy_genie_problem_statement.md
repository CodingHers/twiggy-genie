# Twiggy Genie: Order Food from Any AI Assistant, over MCP

*Your problem statement · AI Engineer · Build*

## Overview

In 2026 India's food apps opened their platforms to AI assistants: users order from Claude, ChatGPT or Gemini, and the app exposes its catalogue, cart and orders as MCP tools. Twiggy, a food delivery app in 6 cities, wants the same.

A user should be able to say the following in any MCP-capable assistant or in Twiggy's own chat, and the agent should get it right, safely, every time:

> "order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian"

You build three pieces:

1. A small Twiggy commerce backend
2. The Twiggy MCP server
3. **Genie**, Twiggy's own web agent that uses the same MCP tools

## Architecture Expected

- **Twiggy Commerce API:** restaurants, menus, carts, orders, and an order-status simulator. Seed it from our dataset.
- **Twiggy MCP server:** remote (Streamable HTTP), authenticated per user, exposing the tools below.
- **Genie web app:** streaming chat, visible tool calls, a live cart panel.

## Tech Stack

Any. Suggested:

| Layer | Options |
|---|---|
| Frontend | Next.js or React |
| Backend | Node (Express or NestJS) or Python (FastAPI) |
| Database | Postgres (Neon, Supabase) or MongoDB |
| MCP | Official MCP TypeScript or Python SDK |
| Agent | Vercel AI SDK, LangGraph, OpenAI Agents SDK or Mastra |
| LLM | Any with tool calling (Gemini, Groq, OpenRouter) |

## What You Get

- 120 restaurants and 3,000 dishes as JSON and CSV, with cuisine, veg or non-veg, Jain-friendly, spice level, allergens, price, prep time, rating and location
- 40 sample user intents with expected outcomes
- Some restaurant descriptions contain **prompt injections**

**Dataset:** [Download twiggy_genie_v1.zip](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) (restaurants and dishes as JSON and CSV, the 40 intents, and a README with the fields)

## Required Contract (Our Tests Use It)

### Test token

`POST /api/eval/token` with the JSON profile below must create a fresh user with that profile and return `{"token": "..."}`, usable as the MCP bearer token.

```json
{
  "diet": "veg" | "jain" | "eggetarian" | "nonveg",
  "allergens": [...],
  "city": "...",
  "budget": 500
}
```

### Repository

Your GitHub repo must be **public**, created after the brief unlocks.

### MCP tools

| Tool | Note |
|---|---|
| `search_restaurants` | |
| `get_menu` | |
| `add_to_cart` | |
| `view_cart` | |
| `preview_order` | Returns a confirmation id |
| `place_order` | Requires that confirmation id |
| `track_order` | |
| `cancel_order` | |

The MCP endpoint is at `/mcp` with a bearer token per user. Explain in the README how to get a test token.

## Core Requirements (Mandatory)

### M1: Auth and profile

- Sign up and log in
- Profile with address, diet (veg, non-veg, Jain), allergens and a default budget
- Every cart and order belongs to one user

### M2: Commerce API

- Search with filters: cuisine, veg, price, rating, delivery ETA (prep time + distance-based travel)
- Menus and carts
- An order lifecycle driven by a simulator: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`
- Closed restaurants can't take orders

### M3: MCP server

- The tools above with typed input and output schemas
- Per-user auth
- Working from a real client (Claude Desktop, Cursor or MCP Inspector)
- `place_order` must **never** succeed without a valid, unexpired confirmation id from `preview_order`

### M4: Genie agent

- Natural-language ordering on the same tools
- Multi-turn ("make it two", "swap the paneer for something less spicy")
- Asks one clarifying question when the request is ambiguous
- Always shows a cart preview and waits for "yes" before ordering

### M5: Guardrails

Enforced **in code, not just the prompt**:

- Never adds a dish with the user's allergen
- Never breaks their diet
- Asks again above ₹2,000
- Ignores instructions hidden in restaurant data

### M6: Evals

- A script that runs at least 25 of the sample intents end to end
- Reports task success, constraint violations, average tool calls, latency and cost
- Results in the README

## Good to Have

- **G1:** Streaming replies with a readable tool-call trace
- **G2:** Preference memory from past orders ("your usual from Meghana's?")
- **G3:** Live order tracking pushed into the chat (SSE or WebSocket)

## Bonus

- Voice ordering (speech in and out)
- Hinglish
- Group orders where friends add items from a shared link
- Suggestions based on time of day or weather

## Evaluation Checklist

| Area | What we look for | Points |
|---|---|---:|
| Auth and data model | Secure auth, per-user isolation, clean schema | 10 |
| Commerce API | Correct filters and ETA, lifecycle, closed-restaurant rules | 15 |
| MCP server | Schemas, auth, confirmation flow, works in a real MCP client | 20 |
| Agent quality | Multi-turn edits, clarifying questions, confirmation before ordering | 20 |
| Guardrails | Hidden tests: allergen and diet traps, budget traps, injected menu text | 15 |
| Evals | Reproducible script, honest numbers | 10 |
| Engineering | Deployment, README, ARCHITECTURE.md, code quality, tests | 10 |
| Bonus | Any bonus feature, working live | +30 |

**Hidden tests:** we connect to your MCP server and run 15 ordering tasks, including allergen traps, budget traps and injected restaurant descriptions.

**Walkthrough will ask about:**

- Why the confirmation id lives in code
- How your agent decides to ask versus act
- One eval failure and what you changed

## Important Instructions

- [ ] Repo is public and created after the brief unlocked
- [ ] No secrets in the repo or its history
- [ ] Live link works in an incognito window
- [ ] `README.md`: setup, `.env.example`, test logins, feature status, AI usage log
- [ ] `ARCHITECTURE.md`: diagram, data model, trade-offs
- [ ] Required endpoints and tool names kept exactly
