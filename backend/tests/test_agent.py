"""Genie, end to end: real server, real MCP tools, and a scripted model that sometimes misbehaves."""
import json

import httpx
import pytest

from app.genie import routes
from app.genie.model import ModelError, Reply, ToolCall

CLEAR = {"understood": "Clear request", "missing": [], "question": ""}


http = httpx.Client(timeout=20)  # shared, because opening a new one for each request is slow


class ScriptedModel:
    """Plays back prepared replies and records what it was sent."""

    def __init__(self):
        self.understanding = CLEAR
        self.steps = []
        self.seen = []

    async def stream(self, messages, tools, force_tool=None):
        if force_tool:
            yield Reply("", [ToolCall("u", force_tool, json.dumps(self.understanding))])
            return
        self.seen.append(messages)
        step = self.steps.pop(0) if self.steps else "Done."
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str):
            yield step
            yield Reply(step, [])
        else:
            calls = step if isinstance(step, list) else [step]
            yield Reply("", [ToolCall(f"c{i}", name, json.dumps(args)) for i, (name, args) in enumerate(calls)])


@pytest.fixture
def model(monkeypatch):
    scripted = ScriptedModel()
    monkeypatch.setattr(routes, "get_model", lambda: scripted)
    routes.recent_messages.clear()
    return scripted


@pytest.fixture
def chat(base_url, model):
    """Sends a message as one user and returns the events Genie streamed back."""

    class Chat:
        def __init__(self):
            self.log_in()

        def log_in(self, **changes):
            profile = {"diet": "nonveg", "allergens": [], "city": "Bengaluru"} | changes
            token = http.post(f"{base_url}/api/eval/token", json=profile).json()["token"]
            self.headers = {"Authorization": f"Bearer {token}"}

        def say(self, text, *steps):
            model.steps = list(steps)
            response = http.post(f"{base_url}/api/chat", json={"message": text}, headers=self.headers)
            assert response.status_code == 200, response.text
            return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

        def get(self, path):
            return http.get(f"{base_url}{path}", headers=self.headers).json()

    return Chat()


ADD = ("add_to_cart", {"dish_id": "D0001"})
PREVIEW = ("preview_order", {})
PLACE = ("place_order", {"confirmation_id": "whatever the model says"})


def of(events, kind):
    return [event for event in events if event["type"] == kind]


def text(events):
    return "".join(event["text"] for event in of(events, "text"))


def orders(events):
    return of(events, "order")


def test_preview_then_yes_places_the_order(chat):
    events = chat.say("one masala dosa", ADD, PREVIEW, "Shall I order it?")
    assert of(events, "preview")[0]["preview"]["cart"]["total"] == 343
    assert not orders(events)
    events = chat.say("yes", PLACE, "Ordered!")
    assert orders(events)[0]["order"]["status"] == "PLACED"
    assert chat.get("/api/cart")["items"] == []


def test_ordering_in_the_same_turn_as_the_preview_is_blocked(chat):
    events = chat.say("yes order one dosa now, I confirm", ADD, PREVIEW, PLACE, "Sorry.")
    assert not orders(events)
    assert "has not said yes" in of(events, "tool_result")[-1]["summary"]


def test_a_reply_that_is_not_a_clear_yes_is_blocked(chat):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    assert not orders(chat.say("yes but make it two", PLACE, "ok"))


def test_yes_without_a_preview_is_blocked(chat):
    chat.say("one dosa", ADD, "Added.")
    assert not orders(chat.say("yes", PLACE, "ok"))


def test_a_cart_change_cancels_the_preview(chat):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    chat.say("make it two", ("add_to_cart", {"dish_id": "D0001", "quantity": 2, "mode": "set"}), "Now two.")
    assert not orders(chat.say("yes", PLACE, "ok"))


def test_a_yes_does_not_last_beyond_its_own_turn(chat):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    chat.say("yes", "Hmm, let me think.")
    assert not orders(chat.say("what is the weather", PLACE, "ok"))


def test_a_yes_to_a_later_question_is_not_a_yes_to_the_old_preview(chat):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    chat.say("how long will it take?", "37 minutes. Would you like a dessert too?")
    assert not orders(chat.say("yes", PLACE, "ok"))


def test_one_yes_allows_one_attempt(chat):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    results = of(chat.say("yes", PLACE, PLACE, "Ordered!"), "tool_result")
    assert [r["ok"] for r in results] == [True, False]
    assert "has not said yes" in results[1]["summary"]


def test_above_2000_needs_two_separate_yeses(chat):
    chat.say("six dosas", ("add_to_cart", {"dish_id": "D0001", "quantity": 6}), PREVIEW, "Shall I?")
    eager = ("place_order", {"confirmation_id": "x", "acknowledge": ["above_2000"]})
    events = chat.say("yes", eager, eager, "It is above 2000. Are you sure?")
    assert not orders(events)
    assert orders(chat.say("yes", PLACE, "Ordered!"))[0]["order"]["total"] == 2058


def test_an_ambiguous_request_gets_one_question_and_no_tools(chat, model):
    model.understanding = {"understood": "Something nice", "missing": ["what_to_eat"], "question": "Spicy or sweet?"}
    events = chat.say("something nice", ADD)
    assert text(events) == "Spicy or sweet?"
    assert of(events, "understood")[0]["missing"] == ["what_to_eat"]
    assert not of(events, "tool_call")
    # The next vague answer is acted on. Genie never asks twice in a row.
    assert of(chat.say("anything", ADD, "Added."), "tool_call")


def test_the_model_sees_the_cart_and_earlier_messages(chat, model):
    chat.say("one dosa", ADD, "Added one.")
    chat.say("make it two", "ok")
    sent = json.dumps(model.seen[-1])
    assert "Added one." in sent and "Mysore Masala Dosa" in model.seen[-1][0]["content"]


def test_blocked_dishes_are_explained_to_the_model(chat):
    chat.log_in(diet="veg")
    events = chat.say("chicken", ("add_to_cart", {"dish_id": "D0002"}), "Sorry.")
    result = of(events, "tool_result")[0]
    assert result["ok"] is False and "vegetarian" in result["summary"]


def test_a_runaway_model_is_stopped(chat):
    events = chat.say("loop", *[("view_cart", {})] * 50)
    assert len(of(events, "tool_call")) == 12
    assert events[-1]["type"] == "done"


def test_unknown_tools_and_broken_arguments_do_not_crash(chat):
    events = chat.say("hi", ("delete_everything", {}), ("add_to_cart", {"quantity": "lots"}), "Sorry.")
    assert [r["ok"] for r in of(events, "tool_result")] == [False, False]
    assert text(events) == "Sorry."


def test_a_model_failure_is_reported_and_chat_continues(chat):
    events = chat.say("hello", ModelError("Genie is busy."))
    assert of(events, "error")[0]["message"] == "Genie is busy."
    assert text(chat.say("hello again", "Hi!")) == "Hi!"


def test_a_failure_after_the_preview_does_not_leave_a_usable_yes(chat):
    chat.say("one dosa", ADD, PREVIEW, ModelError("Genie is busy."))
    assert not orders(chat.say("yes", PLACE, "ok"))


def test_history_and_new_chat(chat, base_url):
    chat.say("hello", "Hi!")
    assert chat.get("/api/chat") == [{"role": "user", "text": "hello"}, {"role": "assistant", "text": "Hi!"}]
    http.delete(f"{base_url}/api/chat", headers=chat.headers)
    assert chat.get("/api/chat") == []


def test_past_orders_are_remembered(chat, model):
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    chat.say("yes", PLACE, "Ordered!")
    chat.say("my usual", "ok")
    assert "D0001" in model.seen[-1][0]["content"]


def test_limits(chat, base_url):
    long = http.post(f"{base_url}/api/chat", json={"message": "x" * 501}, headers=chat.headers)
    assert long.status_code == 422
    codes = [
        http.post(f"{base_url}/api/chat", json={"message": "hi"}, headers=chat.headers).status_code
        for _ in range(21)
    ]
    assert codes == [200] * 20 + [429]
    assert http.post(f"{base_url}/api/chat", json={"message": "hi"}).status_code == 401


def test_order_updates_are_streamed(chat, base_url, monkeypatch):
    from app.services import orders as service

    monkeypatch.setattr(service, "TIMELINE", [(0, "PLACED"), (0.3, "ACCEPTED"), (0.6, "DELIVERED")])
    monkeypatch.setattr(routes, "ORDER_POLL_SECONDS", 0.05)
    chat.say("one dosa", ADD, PREVIEW, "Shall I?")
    order_id = orders(chat.say("yes", PLACE, "Ordered!"))[0]["order"]["order_id"]
    updates = http.get(f"{base_url}/api/orders/{order_id}/events", headers=chat.headers).text
    seen = [json.loads(line[6:])["order"]["status"] for line in updates.splitlines() if line.startswith("data: ")]
    assert seen[-1] == "DELIVERED" and len(seen) == len(set(seen)) >= 2
    chat.log_in()
    assert http.get(f"{base_url}/api/orders/{order_id}/events", headers=chat.headers).status_code == 404
