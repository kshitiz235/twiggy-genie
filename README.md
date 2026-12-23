# Twiggy Genie

Order food in plain language, from any MCP client or from Twiggy's own chat, with diet, allergen and budget rules
enforced in code. Built for India AI Open, Round 2.

**Status:** in progress. The table below is updated as each part works.

| Part | Status |
|---|---|
| Database and dataset loader | Working |
| Accounts and profile (M1) | Not started |
| Commerce API (M2) | Not started |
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
```

This uses a local SQLite file. Set `DATABASE_URL` (see `.env.example`) to use Postgres.

## AI usage log

| Date | Tool | What it was used for |
|---|---|---|
| 23 Dec 2026 | Claude Code | Analysed the dataset, drafted the design and plan, wrote the database models, seed script and their tests |
