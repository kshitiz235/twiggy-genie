# Design B: the alternative, and how it compares

Written 2026-12-24 to test [Design A](design.md) against a serious rival. **Outcome:** Design A was
kept, with the two ideas recommended below added to it.

**In one line each**

- **Design A:** one Python service. The AI model chooses which tool to call next, and code blocks anything unsafe.
- **Design B:** one TypeScript app. The AI model only *understands* the message, and code chooses every step.

## Design B

```
 MCP client ── bearer token ──► /mcp ───────────────┐
                                                    ▼
 Browser ──► Next.js page ──► /api/chat          services ──► Neon Postgres
                                 │                  ▲
              1. model turns the message into a form │
              2. code picks the step and calls the tools
              3. model words the reply
```

**Example.** "Something spicy under 300, no peanuts" becomes a form:

```json
{ "action": "find_food", "min_spice": 3, "max_total": 300, "avoid": ["peanut"], "missing": [] }
```

Code then searches, picks dishes, fills the cart and shows the preview. If `missing` is not empty, code asks one question.

| Decision | Design B |
|---|---|
| Stack | Next.js and TypeScript for the pages, API and MCP server (`mcp-handler`) |
| Database access | Drizzle ORM |
| Hosting | Vercel and Neon |
| Agent | Fixed steps: understand, act, reply. Two model calls per message |
| Confirmation id | A signed token holding the user, cart hash and expiry. `orders.confirmation_id` is unique, so the database itself prevents reuse |
| Order status | Every change is saved in an `order_events` table, giving a full history |

These rules are the same in both designs, because the hidden tests need them: diet and allergen checks on add, preview
and place; closed restaurants; asking again above ₹2,000 or over budget; restaurant text through an allowlist.

### Plan for Design B

| Day | Work |
|---|---|
| Thu 24 | Rewrite the tables, seed and tests in TypeScript; accounts, rules, search |
| Fri 25 | Cart, orders, MCP server, first deployment |
| Sat 26 | Message form, one handler per action, chat page, live cart |
| Sun 27 | Evals on 25+ intents, docs, interview practice, submit |

Bonus features are dropped, and evals land on the last day, leaving little time to fix what they find.

## Comparison

| | Design A (Python, model picks tools) | Design B (TypeScript, code picks steps) | Better |
|---|---|---|---|
| Your experience | FastAPI, SQLAlchemy and React, used in your URL shortener | Next.js and Drizzle would be new, as far as I know | A |
| Work already done | Tables, seed and 10 tests are finished | Rewritten; the dataset findings carry over | A |
| Time left for evals and bonus | Saturday for both | Evals on Sunday, no bonus | A |
| Hidden MCP tests | Rules in shared services | The same rules | Equal |
| Match with the brief | Genie calls the MCP tools as a real client | Code calls them, so it looks less like an agent | A |
| Follow-ups ("swap the paneer for something less spicy") | The model combines tools freely | Each kind of request needs its own handler; unexpected ones fail | A |
| Predictability | The model can take odd paths or waste calls | The same form always leads to the same steps | B |
| Model cost and speed | Several calls per message | About two calls per message | B |
| Explaining "ask or act" | The decision is inside the model, harder to show | The `missing` list is visible and testable | B |
| Languages to manage | Python and TypeScript | TypeScript only | B |
| Hosting cost until 31 Jan | Railway Hobby, listed at $5 a month | Free tiers of Vercel and Neon | B |
| Long chats and live tracking | A normal server, no per-request limit from serverless functions | Vercel's free plan ends a function after 300 seconds, so live tracking must reconnect | A |
| Order history | Current status is calculated, with no record of each change | Every change is recorded | B |
| Simulator | Needs no background job | Saving each change needs a trigger, and Vercel's free scheduled jobs run only once a day | A |

"Match", "follow-ups", "cost" and "predictability" are judgements about the designs. Neither agent has been built or measured.

## Recommendation

**Keep Design A and borrow two ideas from Design B.**

1. **A unique `confirmation_id` on orders.** If the code ever has a bug, the database still refuses a second order for
   the same confirmation. It is one line in Task 4.
2. **A visible ask-or-act decision.** Before acting, Genie fills in a small form with what it understood and what is
   missing. Code asks a question if something essential is missing. The model still chooses tools after that. This
   answers a walkthrough question directly and lets the evals measure it. It adds about one model call when a new
   request starts, in Task 6.

Hosting can also be mixed: Design A works with Neon's free database if Railway's cost is a problem.

**Choose Design B instead if** you already know Next.js well, or if paying for hosting is not possible and no free host
suits the Python service.

## Sources

- Vercel: [function limits](https://vercel.com/docs/functions/limits), [scheduled jobs](https://vercel.com/docs/cron-jobs/usage-and-pricing), [MCP with Next.js](https://vercel.com/docs/mcp/build/nextjs)
- Railway: [pricing plans](https://docs.railway.com/pricing/plans)
- Neon: [free plan limits](https://neon.com/faqs/free-plan-limits-and-quotas)
