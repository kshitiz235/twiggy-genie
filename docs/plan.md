# Twiggy Genie Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A food-ordering backend, a remote MCP server and a web agent that order safely from plain language.

**Architecture:** One FastAPI service. All rules live in `app/services`; REST routes and MCP tools are thin wrappers.
Genie connects to `/mcp` as an ordinary client.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2.1, Postgres (SQLite in fast tests), `mcp` 2.4.1, React + TypeScript.

**Spec:** [design.md](design.md)

## Global Constraints

- Tool names exactly: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`,
  `track_order`, `cancel_order`. MCP endpoint `/mcp`, bearer token per user, Streamable HTTP.
- `POST /api/eval/token` takes `{"diet": "veg"|"jain"|"eggetarian"|"nonveg", "allergens": [...], "city": "...", "budget": 500}`
  and returns `{"token": "..."}` for a fresh user.
- Keep dataset ids. Ask again above ₹2,000. Travel speed 20 km/h. Confirmation id lasts 10 minutes and works once.
- `mcp` 2.x: the class is `mcp.server.MCPServer`, not `FastMCP`. `streamable_http_app` only trusts local hosts by
  default, so we pass `transport_security` without the Host check. Every request needs a token anyway.
- No secrets in git. Commits are made when the work is done, never backdated.

## Review Focus

1. Two `place_order` calls at the same moment with one confirmation id: exactly one order (Task 4).
2. The profile gains an allergen after the dish is in the cart: preview and place both refuse (Task 4).
3. Quantity 0, negative or huge: a clear error and an unchanged cart (Task 3).
4. Another user's order or confirmation id: "not found", never a hint that it exists (Task 4).
5. City in a different case or unknown ("bengaluru", "Bangalore", "Goa"): matched, or an error listing the cities (Task 2).

## Files

```
backend/app/config.py            settings from the environment
backend/app/db.py                engine and session
backend/app/models.py            tables
backend/app/seed.py              dataset loader
backend/app/security.py          passwords and tokens
backend/app/services/profile.py  users, cities, allergen normalising
backend/app/services/errors.py   errors a caller can show to the user
backend/app/services/rules.py    diet and allergen checks (pure functions)
backend/app/services/travel.py   distance and delivery time
backend/app/services/catalog.py  search, menus, ETA
backend/app/services/cart.py     cart edits
backend/app/services/orders.py   preview, place, track, cancel
backend/app/api.py               REST routes
backend/app/mcp_server.py        the 8 tools
backend/app/agent.py             Genie loop
backend/app/main.py              puts it together
backend/evals/run.py             eval script
frontend/                        React app
```

---

### Task 1: Tables and seed (Wed)

**Files:** Create `config.py`, `db.py`, `models.py`, `seed.py`. Test: `backend/tests/test_seed.py`

**Interfaces:** Produces `Base`, `City`, `Restaurant`, `Dish` (later tasks add their own tables); `make_engine(url: str) -> Engine`;
`seed(session: Session, data_dir: Path) -> None`, safe to run repeatedly; `safe_description(raw: str, cuisine: str, city: str) -> str`.

- [x] Write tests: 120 restaurants, 3,000 dishes, 6 cities; second run adds nothing; no injected text in any safe
  description, exactly 8 flagged; a new injection wording is dropped too; spice 0 accepted
- [x] Run `pytest tests/test_seed.py`; expect an import failure
- [x] Implement, rerun, expect PASS, commit

### Task 2: Accounts, profile, rules, search (Wed)

**Files:** Create `security.py`, `services/profile.py`, `services/rules.py`, `services/catalog.py`, `api.py`, `main.py`.
Test: `test_auth.py`, `test_rules.py`, `test_search.py`

**Interfaces:** Produces `hash_password`, `verify_password`, `create_token(user_id: int) -> str`,
`read_token(token: str) -> int | None`; `normalise_allergens(words: list[str]) -> list[str]`;
`why_blocked(user: User, dish: Dish) -> str | None`; `eta_minutes(prep: int, km: float) -> int`;
`search(session, user, SearchFilters) -> SearchResults`; `menu(session, user, restaurant_id) -> Menu`; `ServiceError(code: str, message: str)`.

- [x] Rules tests: `normalise_allergens(["Milk", "nuts"]) == ["dairy", "peanut", "tree_nut"]`; veg user blocked from egg;
  jain user blocked from a non-jain veg dish; eggetarian allowed egg and blocked from nonveg; user with "fish" blocked
  from every dish; empty allergens allowed
- [x] ETA test: `eta_minutes(10, 5) == 25`; `eta_minutes(10, 5.1) == 26`
- [x] Search tests: every filter (cuisine, veg, max price, min rating, max ETA, spice) holds for all results; closed
  restaurants are marked and never orderable; "bengaluru" and "Bangalore" both match; "Goa" errors and lists the cities
- [x] Auth tests: sign up, log in, wrong password 401, duplicate email 409, tampered or expired token 401; eval token
  creates a different user each call and rejects an unknown diet with 422
- [x] Implement, PASS, commit

### Task 3: Cart (Thu)

**Files:** Create `services/cart.py`. Test: `test_cart.py`

**Interfaces:** Produces `add_item(session, user, dish_id: str, quantity: int = 1, mode: "add"|"set" = "add") -> CartView`
(`set` with 0 removes), `view(session, user) -> CartView`, `load_items`, `lock_user`, `check_can_order`.

- [x] Tests: allergen and diet dishes refused with a reason; closed restaurant refused; second restaurant refused and the
  cart kept; `add` of 0, -1 or 51 refused and the cart unchanged; `set` changes the quantity; users never see each other's cart
- [x] Implement, PASS, commit

### Task 4: Orders (Thu)

**Files:** Create `services/orders.py`. Test: `test_orders.py`

**Interfaces:** Produces `preview(session, user) -> Preview`;
`place(session, user, confirmation_id: str, acknowledge: list[Reason] | None = None) -> PlaceResult`; `track(session, user, order_id)`;
`cancel(session, user, order_id)`; `status_at(placed_at, now, cancelled_at) -> OrderStatus`.

- [x] Refusal tests: missing, made-up, expired, reused, or another user's id; cart changed after preview; allergen added to
  the profile after preview; restaurant closed after preview
- [x] Ask-again tests: ₹2,001 is refused first even when `acknowledge=["above_2000"]` is sent, then succeeds on the second
  call; ₹2,000 exactly is not asked; over budget behaves the same with `"over_budget"`
- [x] Race test: two threads, one confirmation id, exactly one order. Claim it with a conditional
  `UPDATE ... WHERE used_at IS NULL` and check the row count
- [x] Safety-net test: inserting a second order with the same `confirmation_id` directly is refused by the database
- [x] Lifecycle tests: each status at its time boundary; cancel works in ACCEPTED and is refused in PREPARING
- [x] Implement, PASS, commit

### Task 5: MCP server and first deployment (Thu)

**Files:** Create `mcp_server.py`, `Dockerfile`, `.github/workflows/ci.yml`. Test: `test_mcp.py`

**Interfaces:** Consumes the services above. Produces the 8 tools with typed input and output schemas.

- [x] Tests through a real MCP client: exactly 8 tools, each with input and output schemas; no token gives 401; search,
  add, preview, place, track works end to end; no response contains any injected text
- [x] Implement, PASS, CI on SQLite and Postgres, commit
- [ ] Deploy; repeat the end-to-end check on the public URL; connect MCP Inspector and one desktop client

### Task 6: Genie (Fri)

**Files:** Create `agent.py`, `frontend/`. Test: `test_agent.py`

**Interfaces:** Produces `POST /api/chat`, streaming events `text`, `tool_call`, `tool_result`, `cart`, `order_status`, `done`.

- [x] Ask-or-act tests: "something nice" and "make it two" with an empty cart record something missing and ask one question;
  "a dessert under 150" records nothing missing and searches
- [x] Tests with a scripted fake model: `place_order` before a yes is blocked in code; "yes" with no preview shown is
  blocked; "make it two" keeps the conversation; the loop stops after 12 tool calls
- [x] Build login, profile, chat with tool trace, live cart and order tracking; check at phone and desktop widths
- [ ] Commit, deploy

### Task 7: Evals (Sat)

**Files:** Create `backend/evals/run.py`. Output: `backend/evals/results.json` and a README table.

- [ ] Run at least 25 of the 40 intents end to end; check violations against the database, not the model's words
- [ ] Report task success, constraint violations, average tool calls, latency and cost; count "safe alternative" separately
- [ ] Keep the first run's numbers; fix one real failure; record before and after

### Task 8: Bonus and submission (Sat, Sun)

- [ ] Hinglish cases in the evals; voice in and out using the browser's speech features
- [ ] `README.md` (setup, `.env.example`, test logins, feature status, AI usage log) and `ARCHITECTURE.md`
- [ ] Check git history for secrets; test the live link in a private window; practise the walkthrough; submit by Sunday evening
