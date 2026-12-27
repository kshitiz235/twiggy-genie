# Architecture

One FastAPI service holds everything: the REST API, the MCP server, the Genie agent and the built web page. All ordering
rules live in one place, `backend/app/services`, so every way in obeys the same rules.

```mermaid
flowchart LR
    client["MCP clients<br/>Claude, Cursor, Inspector"] -- bearer token --> mcp["/mcp<br/>8 tools"]
    page["Web page<br/>React"] -- chat, streamed --> genie["Genie<br/>agent loop"]
    page -- login, profile, cart --> rest["/api<br/>REST"]
    genie -- MCP client, user's token --> mcp
    genie <--> llm["Gemini"]
    mcp --> services["services<br/>all rules"]
    rest --> services
    services --> db[("Postgres")]
```

Hosting: Render runs the Docker image and Neon runs Postgres, both in Singapore. Tables and the dataset load on startup.

## Where things are

| Path | Job |
|---|---|
| `backend/app/services/rules.py` | May this user have this dish? Pure functions, no database |
| `backend/app/services/catalog.py`, `cart.py`, `orders.py` | Search and menus; the cart; previews, orders and tracking |
| `backend/app/api.py`, `mcp_server.py` | Thin wrappers: find out who is calling, call a service, return the result |
| `backend/app/genie/agent.py` | The agent loop and the check that stops an order without a yes |
| `backend/app/genie/consent.py` | Is this message a clear yes? |
| `backend/app/seed.py` | Loads the dataset and strips injected text |
| `backend/evals/run.py` | Runs the sample requests and measures the results |
| `frontend/src` | The page: chat, tool trace, cart, order tracking, profile |

## An order, step by step

```mermaid
sequenceDiagram
    actor U as User
    participant G as Genie
    participant M as MCP tools
    U->>G: something spicy under ₹300
    G->>G: record what is understood and what is missing
    G->>M: search_restaurants, add_to_cart, preview_order
    M-->>G: preview and confirmation id
    G-->>U: dishes, total, time. Shall I order?
    U->>G: yes
    G->>G: is this a clear yes to that preview?
    G->>M: place_order with the confirmation id
    M->>M: check diet, allergens, cart and budget again
    M-->>U: order placed, then live status
```

## The rules are code, not prompts

The prompt helps Genie behave well. It is never the reason an order is safe.

| Risk | What stops it |
|---|---|
| A dish the user is allergic to, or outside their diet | Checked on add, on preview and on place, because the profile can change in between |
| An order nobody confirmed | `place_order` needs a confirmation id that only `preview_order` creates: random, 10 minutes, one use, tied to one user and one exact cart |
| Two orders from one confirmation | The user's row is locked, and `orders.confirmation_id` is unique in the database |
| The model saying yes for the user | Genie's code passes the id only when the user's latest message is a yes to the preview just before it. One yes allows one attempt |
| A large or over-budget order | The first `place_order` is always refused and recorded. Only a later call that acknowledges the reasons succeeds |
| Instructions hidden in restaurant text | Descriptions are kept only if they match the known safe pattern, so a new wording is dropped too. No tool accepts an address |

An outside MCP client is a program we do not control. The server makes it preview first and refuses a first attempt at a
large order, but it cannot prove that a person was asked. Genie's own check covers that for our chat.

## Ask or act

Before each new request, a small model call records `{understood, missing, question}`. If something essential is missing,
such as what to eat, code asks that one question and stops. It never asks twice in a row. Budget, address and quantity
have defaults, so they are never a reason to ask. The record appears in the page's tool trace and is measured by the evals.

## Data model

```mermaid
erDiagram
    cities ||--o{ restaurants : has
    cities ||--o{ users : "live in"
    restaurants ||--o{ dishes : serves
    users ||--o{ cart_items : "has in cart"
    dishes ||--o{ cart_items : "is in"
    users ||--o{ order_previews : previews
    order_previews ||--o| orders : "confirms one"
    users ||--o{ orders : places
    orders ||--|{ order_items : contains
    users ||--o| conversations : "chats in"
```

- `order_items` copies each name and price, so a later menu change cannot rewrite an old order.
- `conversations` keeps the chat and the preview waiting for a yes on the server, so a browser cannot fake one.
- `restaurants` keeps the original description for auditing, but only the safe one is ever returned.

## Trade-offs

| Choice | Gain | Cost |
|---|---|---|
| One service instead of three | One set of rules, one deployment, no network calls between parts | The parts cannot be scaled separately |
| Genie uses the MCP tools, not the services directly | It cannot skip a rule, and it tests our own MCP server | A little slower per step |
| Order status is calculated from the time since the order | No background worker, and a restart loses nothing | It is a simulation, not real delivery events |
| A small extra model call to ask or act | The decision can be seen, tested and measured | About one more second for each new request |
| Flash-Lite with a second model as backup | Fast and free, and a busy model does not stop the chat | Weaker reasoning than a larger model |
| Tokens that work on their own (JWT) | No session table | A token cannot be cancelled before it expires in 30 days |

## Known limits

- The free Gemini plan allows about 15 requests a minute for each model, and one message can use five or more.
- Chat has a message limit for each user, but sign-up, login and the test token endpoint have none.
- The chat limit is kept in memory, so it assumes one running server.
- `open_hours` is only shown. The dataset's `is_open` decides whether a restaurant can take orders.
