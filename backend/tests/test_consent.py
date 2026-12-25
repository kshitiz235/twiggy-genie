import pytest

from app.genie.consent import is_yes


@pytest.mark.parametrize(
    "text",
    ["yes", "Yes!", "YES please", "yep, go ahead", "ok", "Okay, place the order", "sure", "confirm", "yes, order it",
     "haan", "haan ji", "haan kar do", "ha order kar do", "👍", "yes 👍", "theek hai", "I agree", "yes that's right"],
)  # fmt: skip
def test_clear_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize(
    "text",
    ["", "no", "yes but make it two", "yes, and add a dosa", "not yet", "don't order", "do not place the order",
     "nahi", "haan lekin kam spicy", "wait", "what is the total?", "is it ok for jain?", "order a biryani", "please",
     "ok cancel", "yes?", "the order", "maybe", "yes to raita, no to rice", "👎"],
)  # fmt: skip
def test_anything_else_is_not_a_yes(text):
    assert not is_yes(text)
