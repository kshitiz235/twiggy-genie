"""The eval script's own scoring has to be right, or its numbers mean nothing."""
import pytest

from evals.run import is_available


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
