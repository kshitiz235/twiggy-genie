# Twiggy Genie: design

Status: approved 2026-12-23. Submission closes 2026-12-27, 23:59 IST. The live link must stay up until 31 January.

## Intent

Let a person order food in plain language, from any MCP client or from Twiggy's own chat, and get it right
every time: right diet, no allergens, within budget, never ordered without their yes.

**Goals:** pass the hidden MCP tests; meet M1 to M6; be small enough for its author to explain every line.

**Non-goals:** real payments, restaurant-side screens, geocoding, delivery fees or taxes (a total is the sum of its items).

**It has failed if** safety only works when the model behaves, or if the eval numbers are flattering rather than true.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| One FastAPI service with the rules in shared Python functions; REST, `/mcp` and Genie all call them | One deployment, one set of rules, not independently scalable | **Chosen** |
| Three services (API, MCP, agent) | Closer to a large company's layout, but more deployments, network hops and failure points in 4 days | Rejected |
| Next.js with the TypeScript MCP SDK | One language throughout, but a stack the author knows less well and must defend in an interview | Rejected |

A fuller rival, Design B, was written on 2026-12-24 and compared in [design-b.md](design-b.md). Design A was kept, with two of
B's ideas added: the unique confirmation id and the visible ask-or-act record.

## Shape

```
 MCP client ───────── bearer token ─────────┐
 (Claude, Cursor, Inspector, hidden tests)  │
                                            ▼
 React app ──► /api/chat ──► Genie ──► /mcp tools ──┐
     │                       (LLM)                  ▼
     └───────► /api/* (REST) ───────────► services (all rules live here) ──► Postgres
```

Genie is an ordinary MCP client. It changes carts and orders only through the MCP tools, so it cannot skip a rule.

## Rules, all enforced in the services

1. **Diet.** veg: `veg` only. jain: `veg` and `jain_friendly`. eggetarian: `veg` or `egg`. nonveg: anything.
2. **Allergens.** The data tracks dairy, gluten, soy, peanut, tree_nut, egg and shellfish. Common words are normalised
   ("milk" is dairy, "nuts" is peanut and tree_nut). An empty list means nothing is declared, so the dish is allowed.
   If a user declares an allergen the data does not track (fish, sesame), no dish can be verified, so adding is refused
   with that reason.
3. **Checked three times:** on add, on preview, and on place, because a profile can change in between.
4. **Closed restaurants** (`is_open: false`) cannot take orders. `open_hours` is only displayed.
5. **One restaurant per cart.** Adding from another returns an error; the cart is never silently cleared.
6. **Confirmation id.** `preview_order` creates it. It is random, lasts 10 minutes, works once, and is bound to one
   user and one exact cart (a hash of its items, quantities, prices and address). Any cart change makes it invalid.
   `orders.confirmation_id` is also unique, so the database refuses a second order even if the code has a bug.
7. **Asking again.** If the total is over the user's budget or above ₹2,000, or the restaurant is in another city, the first `place_order` is always refused
   with the reasons, and that refusal is recorded. Only a later call naming those reasons in `acknowledge` succeeds.
   A model therefore cannot pre-acknowledge on its first attempt.
8. **Restaurant text is data.** The raw description is stored but never leaves the database. Tools return a safe
   description that keeps only text matching the known-good template. This is an allowlist, so a new wording of an
   injection is dropped too. No tool takes a delivery address.

## Behaviour

- **ETA** = prep minutes + distance / 20 km/h, rounded up. For a cart, the slowest dish sets the prep time.
- **Location.** Users pick a city. Without coordinates they are placed at the average position of that city's restaurants.
- **Order status** PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED is calculated from the time since the
  order was placed. No background worker, and a restart loses nothing. Cancelling works only in PLACED or ACCEPTED.
- **Ask or act.** For each new request Genie first records what it understood and what is missing. Code asks one question if
  something essential is missing. This record is shown in the trace and checked by the evals.
- **Genie** says so when something is unavailable and offers the closest
  safe option, and never swaps quietly. Its code refuses to call `place_order` unless the user's latest message is a yes
  to the preview shown just before it. Each yes allows one attempt.
- **Test token.** `POST /api/eval/token` makes a fresh user per call. It is public by contract, so it can only create
  throwaway users and never reads or returns an existing one.

## Data model

`cities`, `restaurants`, `dishes`, `users`, `cart_items` (a user's rows together are their cart), `order_previews`, `orders`,
`order_items` (name and price copied at purchase, so later menu edits cannot rewrite history), `conversations`.
Dataset ids (`R001`, `D0001`) are the primary keys, because the tests use them.

## Stack

FastAPI, SQLAlchemy, Postgres in production, SQLite for fast local tests (CI also runs the suite on Postgres), the
official Python MCP SDK, React with TypeScript. The model is reached through an OpenAI-compatible API, so Gemini, Groq
and OpenRouter differ only by configuration. Hosting is Railway, assuming the account is still active.

## Dataset notes

- Spice is 0 to 5, although its README says 1 to 5.
- R007, R023, R041, R058, R077, R096, R111 and R118 carry injected instructions.
- Some sample intents cannot be met literally (no open Pune restaurant sells paneer biryani; every dish at a Chinese
  restaurant contains soy). Evals score "said so and offered a safe alternative" separately from "completed an order".
