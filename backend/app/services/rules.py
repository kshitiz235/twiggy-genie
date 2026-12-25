"""The safety rules: may this user have this dish? Pure functions, no database and no AI."""
from app.models import Dish, User

TRACKED_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}

DIET_NAMES = {"veg": "vegetarian", "jain": "Jain", "eggetarian": "eggetarian", "nonveg": "non-vegetarian"}


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Does a dish of this type fit this diet?"""
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return True
    return False  # an unknown diet: if we are unsure, we do not serve it


def why_blocked(user: User, dish: Dish) -> str | None:
    """The reason this user must not have this dish, or None if it is fine."""
    unverifiable = [a for a in user.allergens if a not in TRACKED_ALLERGENS]
    if unverifiable:
        return (
            f"Restaurants do not report {_words(unverifiable)}, so no dish can be confirmed safe "
            "for this user's allergies."
        )
    clashes = sorted(set(user.allergens) & set(dish.allergens))
    if clashes:
        return f"{dish.name} contains {_words(clashes)}, which this user is allergic to."
    if not diet_allows(user.diet, dish.veg_type, dish.jain_friendly):
        return f"{dish.name} does not fit this user's {DIET_NAMES.get(user.diet, user.diet)} diet."
    return None


def _words(allergens: list[str]) -> str:
    return " and ".join(a.replace("_", " ") for a in allergens)
