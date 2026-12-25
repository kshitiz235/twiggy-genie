"""Genie's loop: understand the message, ask or act, use tools, reply.

The model chooses which tools to use. This file decides what it is allowed to do:
place_order runs only when the user's latest message is a clear yes to the preview
they were shown just before it, and each yes allows a single attempt.
"""
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.genie import prompts
from app.genie.consent import is_yes
from app.genie.model import Reply, ToolCall
from app.genie.tools import ToolOutcome, TwiggyTools

MAX_TOOL_CALLS = 12
REMEMBERED_TURNS = 8

BLOCKED = (
    "Blocked: the user has not said yes to a preview shown in the message just before. "
    "Show the preview with preview_order, ask, and wait for their next message."
)
STUCK = "Sorry, I got a bit lost there. Could you say that another way?"


@dataclass
class ChatState:
    """What is remembered between messages. Saved in the database by routes.py."""

    messages: list[dict] = field(default_factory=list)
    pending: dict | None = None  # {"confirmation_id": ..., "reasons": [...]} awaiting a yes
    asked_last: bool = False


class Genie:
    def __init__(self, model, tools: TwiggyTools, state: ChatState, context: str):
        self._model = model
        self._tools = tools
        self._state = state
        self._context = context
        self._usage = {"input_tokens": 0, "output_tokens": 0, "model_calls": 0, "tool_calls": 0}
        self._consent: dict | None = None  # the preview the user just said yes to
        self._attempted_id: str | None = None

    async def answer(self, text: str) -> AsyncIterator[dict]:
        """Handle one user message, yielding events for the page as they happen."""
        state = self._state
        # A yes counts only right after its preview, so the pending preview is taken here and not kept.
        self._consent = state.pending if state.pending and is_yes(text) else None
        state.pending = None
        state.messages = _recent(state.messages) + [{"role": "user", "content": text}]

        cart = await self._tools.call("view_cart", {})
        system = f"{prompts.GENIE}\n{self._context}\nCurrent cart: {cart.text}"

        if self._consent is None:
            understanding = await self._understand(system)
            yield {"type": "understood", **understanding}
            if understanding["missing"] and understanding["question"] and not state.asked_last:
                state.asked_last = True
                yield {"type": "text", "text": understanding["question"]}
                state.messages.append({"role": "assistant", "content": understanding["question"]})
                yield {"type": "done", "usage": self._usage}
                return
        state.asked_last = False

        async for event in self._act(system):
            yield event
        yield {"type": "done", "usage": self._usage}

    async def _understand(self, system: str) -> dict:
        """The ask-or-act decision, as data we can show, test and measure."""
        messages = [
            {"role": "system", "content": f"{system}\n\n{prompts.UNDERSTAND}"},
            *self._state.messages,
        ]
        tool = prompts.UNDERSTAND_TOOL
        reply = Reply("")
        async for part in self._model.stream(messages, [tool], force_tool=tool["function"]["name"]):
            if isinstance(part, Reply):
                reply = part
        self._count(reply)
        found = (_parse(reply.tool_calls[0]) if reply.tool_calls else None) or {}
        missing = found.get("missing")
        return {
            "understood": str(found.get("understood") or ""),
            "missing": [str(item) for item in missing] if isinstance(missing, list) else [],
            "question": str(found.get("question") or ""),
        }

    async def _act(self, system: str) -> AsyncIterator[dict]:
        messages = self._state.messages
        while True:
            may_use_tools = self._usage["tool_calls"] < MAX_TOOL_CALLS
            reply = Reply("")
            async for part in self._model.stream(
                [{"role": "system", "content": system}, *messages], self._tools.schemas if may_use_tools else []
            ):
                if isinstance(part, Reply):
                    reply = part
                else:
                    yield {"type": "text", "text": part}
            self._count(reply)

            if not reply.tool_calls or not may_use_tools:
                if not reply.text.strip():
                    yield {"type": "text", "text": STUCK}
                messages.append({"role": "assistant", "content": reply.text.strip() or STUCK})
                return

            messages.append(reply.as_message())
            for call in reply.tool_calls:
                self._usage["tool_calls"] += 1
                arguments = _parse(call)
                yield {"type": "tool_call", "name": call.name, "arguments": arguments or {}}
                outcome = await self._run(call.name, arguments)
                yield {
                    "type": "tool_result",
                    "name": call.name,
                    "ok": outcome.ok,
                    "summary": _summary(call.name, outcome),
                }
                async for event in self._after(call.name, outcome):
                    yield event
                messages.append({"role": "tool", "tool_call_id": call.id, "content": outcome.text})

    async def _run(self, name: str, arguments: dict | None) -> ToolOutcome:
        if name not in self._tools.names:
            return ToolOutcome(False, f"There is no tool called {name}.")
        if arguments is None:
            return ToolOutcome(False, "The arguments were not valid JSON.")
        if name == "place_order":
            if self._consent is None:
                return ToolOutcome(False, BLOCKED)
            arguments = {
                "confirmation_id": self._consent["confirmation_id"],
                "acknowledge": self._consent["reasons"] or None,
            }
            self._attempted_id = self._consent["confirmation_id"]
            self._consent = None  # one yes, one attempt
        return await self._tools.call(name, arguments)

    async def _after(self, name: str, outcome: ToolOutcome) -> AsyncIterator[dict]:
        """Keep track of the pending preview and send the page what changed."""
        if not outcome.ok:
            return
        data = outcome.data
        if name == "add_to_cart":
            self._state.pending = None
            yield {"type": "cart", "cart": data}
        elif name == "preview_order":
            self._state.pending = {"confirmation_id": data["confirmation_id"], "reasons": []}
            shown = {key: value for key, value in data.items() if key != "confirmation_id"}
            yield {"type": "preview", "preview": shown}
        elif name == "place_order" and data["status"] == "needs_confirmation":
            self._state.pending = {"confirmation_id": self._attempted_id, "reasons": data["reasons"]}
            yield {"type": "needs_confirmation", "reasons": data["reasons"]}
        elif name == "place_order":
            yield {"type": "order", "order": data["order"]}
            yield {"type": "cart", "cart": (await self._tools.call("view_cart", {})).data}
        elif name in ("track_order", "cancel_order"):
            yield {"type": "order", "order": data}

    def _count(self, reply: Reply) -> None:
        self._usage["model_calls"] += 1
        self._usage["input_tokens"] += reply.input_tokens
        self._usage["output_tokens"] += reply.output_tokens


def _parse(call: ToolCall) -> dict | None:
    try:
        arguments = json.loads(call.arguments or "{}")
    except json.JSONDecodeError:
        return None
    return arguments if isinstance(arguments, dict) else None


def _recent(messages: list[dict]) -> list[dict]:
    """The last few turns, cut at a user message so a tool call is never separated from its result."""
    starts = [i for i, message in enumerate(messages) if message["role"] == "user"]
    return messages[starts[-REMEMBERED_TURNS] :] if len(starts) > REMEMBERED_TURNS else messages


def _summary(name: str, outcome: ToolOutcome) -> str:
    """One line for the tool trace on the page."""
    data = outcome.data
    if not outcome.ok:
        return outcome.text
    if name == "search_restaurants":
        dishes = sum(len(r["dishes"]) for r in data["restaurants"])
        hidden = f", {data['hidden_by_profile']} left out for your profile" if data["hidden_by_profile"] else ""
        return f"{dishes} dishes at {len(data['restaurants'])} restaurants{hidden}"
    if name == "get_menu":
        return f"{len(data['dishes'])} dishes at {data['restaurant']['name']}"
    if name in ("add_to_cart", "view_cart"):
        return f"Cart total ₹{data['total']}"
    if name == "preview_order":
        return f"Total ₹{data['cart']['total']}, about {data['cart']['eta_minutes']} minutes"
    if name == "place_order":
        return data["message"] if data["status"] == "placed" else "Needs a second yes"
    return f"Order {data['order_id']}: {data['status'].replace('_', ' ').lower()}"
