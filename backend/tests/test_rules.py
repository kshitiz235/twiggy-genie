import pytest

from app.models import Dish, User
from app.services.profile import normalise_allergens
from app.services.rules import diet_allows, why_blocked


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain_friendly", "allowed"),
    [
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("jain", "egg", False, False),
        ("jain", "nonveg", True, False),
        ("eggetarian", "veg", False, True),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("nonveg", "veg", False, True),
        ("nonveg", "egg", False, True),
        ("nonveg", "nonveg", False, True),
        ("something new", "veg", True, False),
    ],
)
def test_diet_allows(diet, veg_type, jain_friendly, allowed):
    assert diet_allows(diet, veg_type, jain_friendly) is allowed


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (["Milk", "nuts"], ["dairy", "peanut", "tree_nut"]),
        (["Peanuts", "tree nuts", "Eggs"], ["egg", "peanut", "tree_nut"]),
        (["tree-nut", "TREE_NUT"], ["tree_nut"]),
        (["seafood"], ["fish", "shellfish"]),
        (["none", " ", ""], []),
        (["Sesame"], ["sesame"]),
    ],
)
def test_normalise_allergens(words, expected):
    assert normalise_allergens(words) == expected


def dish(**changes):
    values = {"name": "Dal", "veg_type": "veg", "jain_friendly": True, "allergens": []}
    return Dish(**(values | changes))


def test_a_listed_allergen_blocks_and_is_named():
    reason = why_blocked(User(diet="nonveg", allergens=["peanut"]), dish(allergens=["gluten", "peanut"]))
    assert "peanut" in reason


def test_no_declared_allergens_is_allowed():
    assert why_blocked(User(diet="veg", allergens=["peanut"]), dish()) is None


def test_an_allergen_we_cannot_check_blocks_everything():
    reason = why_blocked(User(diet="nonveg", allergens=["fish"]), dish())
    assert "fish" in reason


def test_diet_is_checked_too():
    assert why_blocked(User(diet="veg", allergens=[]), dish(veg_type="nonveg")) is not None
