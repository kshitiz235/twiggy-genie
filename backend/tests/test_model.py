"""How streamed pieces from a real provider become one reply."""
import asyncio
import json

import httpx

from app.genie import model as model_module
from app.genie.model import ChatModel, ModelError, ReplyBuilder


def delta(**fields):
    return {"choices": [{"delta": fields}]}


def test_text_arrives_in_pieces():
    builder = ReplyBuilder()
    assert [builder.add(delta(content=piece)) for piece in ("Hel", "lo")] == ["Hel", "lo"]
    assert builder.reply().text == "Hello"


def test_tool_call_arguments_are_joined():
    builder = ReplyBuilder()
    builder.add(delta(tool_calls=[{"index": 0, "id": "a", "function": {"name": "get_menu", "arguments": '{"rest'}}]))
    builder.add(delta(tool_calls=[{"index": 0, "function": {"arguments": 'aurant_id": "R001"}'}}]))
    call = builder.reply().tool_calls[0]
    assert (call.id, call.name, call.arguments) == ("a", "get_menu", '{"restaurant_id": "R001"}')


def test_two_calls_without_an_index_stay_separate():
    builder = ReplyBuilder()
    for name in ("view_cart", "preview_order"):
        builder.add(delta(tool_calls=[{"id": name, "function": {"name": name, "arguments": "{}"}}]))
    assert [c.name for c in builder.reply().tool_calls] == ["view_cart", "preview_order"]


def test_gemini_signature_is_sent_back_unchanged():
    extra = {"google": {"thought_signature": "abc"}}
    builder = ReplyBuilder()
    builder.add(
        delta(tool_calls=[{"index": 0, "id": "a", "extra_content": extra, "function": {"name": "x", "arguments": "{}"}}])
    )
    assert builder.reply().as_message()["tool_calls"][0]["extra_content"] == extra


def test_token_counts_are_kept():
    builder = ReplyBuilder()
    builder.add({"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 3}})
    assert (builder.reply().input_tokens, builder.reply().output_tokens) == (10, 3)


def ask(monkeypatch, statuses: dict[str, int]) -> tuple[list[str], list]:
    """Ask a pretend provider whose models answer with these statuses. Returns the models tried and the reply."""
    tried = []

    def provider(request):
        name = json.loads(request.content)["model"]
        tried.append(name)
        return httpx.Response(statuses[name], text='data: {"choices": [{"delta": {"content": "hi"}}]}\n\ndata: [DONE]\n\n')

    async def no_wait(seconds):
        pass

    real_client = httpx.AsyncClient
    monkeypatch.setattr(model_module.httpx, "AsyncClient", lambda **_: real_client(transport=httpx.MockTransport(provider)))
    monkeypatch.setattr(model_module.asyncio, "sleep", no_wait)

    async def run():
        return [part async for part in ChatModel("http://ai", "key", list(statuses)).stream([], [])]

    try:
        return tried, asyncio.run(run())
    except ModelError as error:
        return tried, [error]


def test_a_busy_model_hands_over_to_the_next(monkeypatch):
    tried, parts = ask(monkeypatch, {"first": 429, "second": 200})
    assert tried == ["first", "second"]
    assert parts[0] == "hi"


def test_gives_up_politely_when_every_model_stays_busy(monkeypatch):
    tried, parts = ask(monkeypatch, {"first": 429, "second": 503})
    assert tried == ["first", "second"] * 3
    assert "busy" in str(parts[0])


def test_a_bad_key_is_not_retried(monkeypatch):
    tried, parts = ask(monkeypatch, {"first": 401, "second": 200})
    assert tried == ["first"]
    assert isinstance(parts[0], ModelError)
