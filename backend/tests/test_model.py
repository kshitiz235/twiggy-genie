"""How streamed pieces from a real provider become one reply."""
from app.genie.model import ReplyBuilder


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
