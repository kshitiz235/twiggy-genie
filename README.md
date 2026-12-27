# Twiggy Genie

Order food in plain language, from any MCP client or from Twiggy's own chat, with diet, allergen and budget rules
enforced in code. Built for India AI Open, Round 2.

**Status:** in progress. The table below is updated as each part works.

| Part | Status |
|---|---|
| Database and dataset loader | Working |
| Accounts and profile (M1) | Working |
| Commerce API (M2) | Working |
| MCP server (M3) | Working locally, checked with MCP Inspector; not deployed yet |
| Genie agent (M4) | Working locally with Gemini; not yet measured |
| Streaming, tool trace, order memory, live tracking (G1 to G3) | Working locally |
| Guardrails (M5) | Working in the API, MCP server and Genie |
| Evals (M6) | Not started |

Design: [docs/design.md](docs/design.md). Build plan: [docs/plan.md](docs/plan.md).

## Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.seed
.venv\Scripts\python -m pytest
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8010
```

To see the web page, build it first (needs Node 24), then open http://127.0.0.1:8010:

```powershell
cd frontend
npm install
npm run build
```

Before the seed step, copy `.env.example` to `.env` and set `JWT_SECRET` and `GEMINI_API_KEY`. API docs: http://127.0.0.1:8010/docs

This uses a local SQLite file. Set `DATABASE_URL` (see `.env.example`) to use Postgres.

## Connect an MCP client

1. Get a test token. Each call creates a new user with this profile (`diet` is `veg`, `jain`, `eggetarian` or `nonveg`):

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8010/api/eval/token -Method Post -ContentType application/json -Body '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
   ```

2. Connect over Streamable HTTP to `http://127.0.0.1:8010/mcp` with the header `Authorization: Bearer <token>`.

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`,
`cancel_order`. `place_order` needs the confirmation id from `preview_order`. Above ₹2,000 or over budget, its first call
returns `needs_confirmation`; call it again with `acknowledge` once the user agrees.

## AI usage log

| Date | Tool | What it was used for |
|---|---|---|
| 23 Dec 2026 | Claude Code | Analysed the dataset, drafted the design and plan, wrote the database models, seed script and their tests |
| 24 Dec 2026 | Claude Code | Drafted and compared a second design; wrote accounts, allergen rules, search and their tests |
| 25 Dec 2026 | Claude Code | Wrote the cart, ordering, MCP server, Docker and CI files, and their tests |
| 25 Dec 2026 | Claude Code | Wrote the Genie agent, the web page and their tests |
| 27 Dec 2026 | Claude Code | Tried Genie with Gemini, then fixed its language, over-budget handling and rate limits |
