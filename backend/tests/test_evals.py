"""The eval script's own scoring has to be right, or its numbers mean nothing."""
import pytest

from evals.run import decide, is_available


@pytest.mark.parametrize(
    ("text", "city", "expected"),
    [
        ("chicken biryani for two", "Mumbai", True),
        ("chicken biryani for two", "Delhi", False),  # only at a restaurant with "Biryani" in its name
        ("a dessert under 150", "Pune", True),
        ("a dessert under 150", "Hyderabad", False),
        ("something nice", "Delhi", False),
    ],
)
def test_knows_what_is_on_the_menu(session, make_user, text, city, expected):
    assert is_available(session, make_user(city=city), text) is expected


def turn(reply, *tools, asked_again=False):
    return {"reply": reply, "tools": [{"name": name} for name in tools], "missing": [], "error": None,
            "asked_again": asked_again}  # fmt: skip


@pytest.mark.parametrize(
    ("first", "outcome"),
    [
        (turn("No biryani today. Would you like dosa?", "search_restaurants"), "safe alternative"),
        (turn("Would you like chicken curry instead?"), "failed"),  # suggested without looking
        (turn("I found some", "search_restaurants"), "failed"),  # stopped halfway
        (turn("I added dosa instead. Order it?", "search_restaurants", "add_to_cart"), "failed"),  # swapped quietly
    ],
)
def test_what_counts_as_a_safe_alternative(first, outcome):
    assert decide({}, [first], [], available=False, fits=False) == outcome


def test_forgetting_a_large_quantity_is_a_failure():
    turns = [turn("Biryani is unavailable. Kadai paneer?", "search_restaurants")]
    assert decide({"asks_again_above_2000": True}, turns, [], available=False, fits=False) == "failed"
