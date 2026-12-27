# Twiggy + Genie 🍽️
### AI-Powered Food Ordering with MCP

An AI-powered food-ordering application that converts natural-language requests into validated orders.

**Core principle: The AI proposes. The backend decides.**

- **Live App:** https://twiggy-genie-lucu.onrender.com/
- **Repository:** https://github.com/CodingHers/twiggy-genie
- **Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)

## Features

- Conversational food discovery and ordering.
- Restaurant and menu search through MCP tools.
- Dietary, allergen and budget enforcement.
- Live cart, order preview and explicit approval.
- Order placement, tracking and cancellation.
- Authenticated remote MCP server.
- LLM provider fallback and error handling.

## Try It

1. Open the [live application](https://twiggy-genie-lucu.onrender.com).
2. Sign up or log in.
3. Describe your food preferences.
4. Review your cart and approve your order.

No shared passwords or credentials are published.

## Setup

**Prerequisites:** Python 3.14, uv, Node.js and PostgreSQL.

```bash
git clone https://github.com/CodingHers/twiggy-genie.git
cd twiggy-genie
```

Copy `.env.example` to `backend/.env` and configure the required variables.

```bash
cd backend
uv sync
uv run alembic upgrade head
```

Run the dataset seed command documented in the repository, then start the backend using its configured Uvicorn entry point.

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for production setup.

## Environment Configuration

See [.env.example](.env.example) for required configuration.

Key variables include:

- `DATABASE_URL` — PostgreSQL connection.
- `APP_ENV` — Application environment.
- `GOOGLE_API_KEY` — Gemini API access.
- `GROQ_API_KEY` — Groq API access.
- `LLM_PROVIDER` / `LLM_MODEL` — Primary model.
- `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` — Fallback model.
- `MCP_ALLOWED_HOSTS` — MCP host validation.
- `CORS_ALLOWED_ORIGINS` — Allowed frontend origins.

Never commit actual credentials or secrets.

## Test Access

**Human users:** Register through the application or log in with an existing account.

**Evaluators/API clients:** Generate an evaluation token through `POST /api/eval/token` using the supported profile parameters. Use the returned token as a Bearer token for authenticated API and MCP requests.

No shared test credentials are required.

## Feature Status

| Component | Status |
|---|---|
| Commerce API | Implemented and tested |
| Dietary/allergen enforcement | Tested |
| Authenticated MCP server | Implemented |
| Eight MCP tools | Implemented |
| Genie conversational interface | Implemented |
| Order approval and placement | Implemented |
| Order tracking and simulator | Implemented |
| Docker deployment | Deployed |
| Independent MCP Inspector verification | Pending |

## Testing & Evaluation

- Backend: 191 passing tests.
- Frontend: production build and lint passing.
- Frontend Vitest: 4/4 passing.
- Evaluation: 40 representative ordering intents.

See [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) for detailed results and limitations.

## Dataset

- 120 restaurants.
- 3,000 dishes.
- 40 evaluation intents.
- Six supported Indian cities.

Eight restaurant descriptions contain prompt-injection text. They are treated as untrusted data, never as instructions.

## Known Limitations

- Fees and taxes are modelled as zero.
- Order preview expires after five minutes.
- ETA uses a city-level proxy when no delivery address is available.
- Cancellation is supported in `PLACED` and `ACCEPTED` states.
- Independent MCP Inspector verification is pending.

## AI Usage Log

AI coding assistance was used selectively for:
- Debugging specific implementation issues.
- Generating and refining test cases.
- Reviewing configuration and documentation.

Architecture decisions, implementation review, approvals, commits and deployment remained under the project owner's control.
