# Twiggy Genie

Order food in plain language, from any MCP client or from Twiggy's own chat, with diet, allergen and budget rules
enforced in code. Built for India AI Open, Round 2.

**Live:** https://twiggy-genie-8zod.onrender.com · **MCP server:** `https://twiggy-genie-8zod.onrender.com/mcp`

How it works and why: [ARCHITECTURE.md](ARCHITECTURE.md). Earlier design notes: [docs/design.md](docs/design.md).

## Try it

Open the live link and choose **Try it without an account**, or use a test login. The password for both is
`twiggy-demo-2026`.

| Email | Diet | Allergy | City | Budget |
|---|---|---|---|---|
| `veg@twiggy.example` | Vegetarian | Peanut | Bengaluru | ₹500 |
| `nonveg@twiggy.example` | Non-vegetarian | Shellfish | Chennai | None |

These logins are shared, so someone else may have changed the cart or profile. The free host sleeps when nobody visits, so
the first load can take about a minute.

Things to ask: "something spicy under ₹300 in 30 minutes", "something nice", "order 10 masala dosas for the office",
"kuch meetha chahiye, ₹150 ke andar", "where is my order?"

## Features

| Part | Status |
|---|---|
| M1 Accounts and profile: diet, allergies, city, address, budget | Working |
| M2 Commerce API: search, menus, cart, preview, order, track, cancel | Working |
| M3 MCP server: 8 tools, bearer login | Working, live |
| M4 Genie: many-turn chat, one clear question when needed, preview and a yes before every order | Working, live |
| M5 Guardrails in code: diet, allergies, second yes above ₹2,000 or over budget, planted text ignored | Working |
| M6 Evals: `python -m evals.run` | Working |
| G1 Streaming with a readable tool trace | Working |
| G2 Remembers past orders, for "my usual" | Working |
| G3 Live order tracking, pushed into the chat | Working |
| Bonus: Hinglish | Working |
| Bonus: voice, group orders | Not built |

## Eval results

`python -m evals.run` sends all 40 sample requests through the real app and answers "yes" like a customer would. Rules are
checked in the database, not in what Genie says. Model: Gemini Flash-Lite.

| | First run | After fixes |
|---|---|---|
| **Handled correctly** | **72%** | **90%** |
| Did what was asked | 18 | 23 |
| Not on the menu, offered a safe alternative | 11 | 13 |
| Failed | 11 | 4 |
| Constraint violations | 1 | 0 |
| Average tool calls per request | 3.3 | 4.2 |
| Median time per message | 3.6 s | 5.5 s |
| Slowest message | 13.5 s | 61.8 s |
| Average cost per request, at the paid price | $0.008 | $0.010 |

- **Not every request can be met.** For example, no open restaurant in Pune sells paneer biryani. Those count as correct only
  if Genie searched first, ended with a question and added no substitute before a yes.
- **What was fixed:** "jain food, gluten free" got a needless question, 5 times out of 5. A dessert under ₹150 was replaced
  by a ₹319 dish, which was the one violation.
- **What still failed:** two suggestions made without searching, a substitute offered for one person instead of ten, and one
  reply that stopped halfway.
- **The scoring changed too.** The first version was too kind (82% and 100%), so it was made stricter and both runs were judged
  again from their saved conversations.
- **Speed** includes waiting when the free Gemini limit is reached. A request that still got no answer was started again once.

Every conversation is saved in [first_run.json](backend/evals/first_run.json) and [results.json](backend/evals/results.json).

## Run it yourself (Windows PowerShell)

Copy `.env.example` to `.env` and set `JWT_SECRET` and `GEMINI_API_KEY`. Then:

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

API docs: http://127.0.0.1:8010/docs

This uses a local SQLite file. Set `DATABASE_URL` (see `.env.example`) to use Postgres.

## Connect an MCP client

These steps use the local address. For the live server, use `https://twiggy-genie-8zod.onrender.com` instead.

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
| 27 Dec 2026 | Claude Code | Wrote the eval script, ARCHITECTURE.md and most of this README; set up Render and Neon |
