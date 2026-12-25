# Twiggy Genie

Order food in plain language, from any MCP client or from Twiggy's own chat, with diet, allergen and budget rules
enforced in code. Built for India AI Open, Round 2.

**Status:** in progress. The table below is updated as each part works.

| Part | Status |
|---|---|
| Database and dataset loader | Working |
| Accounts and profile (M1) | API working; screens not started |
| Commerce API (M2) | Search and menus in progress; carts and orders not started |
| MCP server (M3) | Not started |
| Genie agent (M4) | Not started |
| Guardrails (M5) | Started: injected restaurant text is removed on load |
| Evals (M6) | Not started |

Design: [docs/design.md](docs/design.md). Build plan: [docs/plan.md](docs/plan.md).

## Setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.seed
.venv\Scripts\python -m pytest
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Before the seed step, copy `.env.example` to `.env` and set `JWT_SECRET`. API docs: http://127.0.0.1:8000/docs

This uses a local SQLite file. Set `DATABASE_URL` (see `.env.example`) to use Postgres.

## AI usage log

| Date | Tool | What it was used for |
|---|---|---|
| 23 Dec 2026 | Claude Code | Analysed the dataset, drafted the design and plan, wrote the database models, seed script and their tests |
| 24 Dec 2026 | Claude Code | Drafted and compared a second design; wrote accounts, allergen rules, search and their tests |
