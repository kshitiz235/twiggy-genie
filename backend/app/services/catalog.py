"""Finding restaurants and dishes."""
import re

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import Dish, Restaurant, User
from app.services.errors import ServiceError
from app.services.rules import why_blocked
from app.services.travel import distance_km, eta_minutes

DISHES_PER_RESTAURANT = 5

# Words people and AI models use to describe food, which never appear in a dish's name.
SPICY_WORDS = {"spicy", "hot", "teekha", "tikha"}
MILD_WORDS = {"mild"}
VEG_WORDS = {"veg", "vegetarian"}
IGNORED_WORDS = {
    "a", "an", "and", "any", "best", "breakfast", "dinner", "dish", "dishe", "food", "for", "good", "light", "lunch",
    "me", "meal", "nice", "non", "nonveg", "order", "please", "snack", "some", "something", "tasty", "the", "with",
}  # fmt: skip


class SearchFilters(BaseModel):
    query: str | None = Field(
        default=None, max_length=100, description="Words from a dish, cuisine or restaurant name"
    )
    cuisine: str | None = Field(default=None, max_length=50)
    veg_only: bool = False
    jain_only: bool = False
    max_price: int | None = Field(default=None, gt=0, description="Highest price of one dish, in rupees")
    min_rating: float | None = Field(default=None, ge=0, le=5, description="Lowest restaurant rating")
    max_eta_minutes: int | None = Field(default=None, gt=0)
    min_spice: int | None = Field(default=None, ge=0, le=5, description="0 is not spicy, 5 is hottest")
    max_spice: int | None = Field(default=None, ge=0, le=5)
    limit: int = Field(default=10, ge=1, le=50)


class DishResult(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int


class MenuDish(DishResult):
    allowed: bool
    blocked_reason: str | None


class RestaurantInfo(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float


class RestaurantResult(RestaurantInfo):
    dishes: list[DishResult]


class ClosedRestaurant(BaseModel):
    id: str
    name: str


class SearchResults(BaseModel):
    restaurants: list[RestaurantResult]
    hidden_by_profile: int = Field(description="Matching dishes left out for the user's allergies or diet")
    hidden_reasons: list[str] = Field(description="A few examples of why")
    closed_restaurants: list[ClosedRestaurant] = Field(description="Had a match, but are closed")
    hint: str | None = Field(default=None, description="What to try when nothing was found")


class Menu(BaseModel):
    restaurant: RestaurantInfo
    dishes: list[MenuDish]


def search(session: Session, user: User, filters: SearchFilters) -> SearchResults:
    """Open restaurants in the user's city, each with its matching dishes that are safe for them."""
    filters = _read_describing_words(filters)
    dishes = session.scalars(
        select(Dish)
        .join(Dish.restaurant)
        .where(Restaurant.city_name == user.city_name)
        .options(joinedload(Dish.restaurant))
    )
    matches: dict[str, list[DishResult]] = {}
    restaurants: dict[str, Restaurant] = {}
    closed: dict[str, ClosedRestaurant] = {}
    reasons: list[str] = []

    for dish in dishes:
        restaurant = dish.restaurant
        result = _dish_result(dish, _distance(user, restaurant))
        if not _matches(result, restaurant, filters):
            continue
        reason = why_blocked(user, dish)
        if reason:
            reasons.append(reason)
        elif not restaurant.is_open:
            closed[restaurant.id] = ClosedRestaurant(id=restaurant.id, name=restaurant.name)
        else:
            restaurants[restaurant.id] = restaurant
            matches.setdefault(restaurant.id, []).append(result)

    best_first = sorted(restaurants.values(), key=lambda r: (-r.rating, r.id))[: filters.limit]
    return SearchResults(
        restaurants=[
            RestaurantResult(
                **_restaurant_info(user, r).model_dump(),
                dishes=sorted(matches[r.id], key=lambda d: (-d.rating, d.price, d.id))[:DISHES_PER_RESTAURANT],
            )
            for r in best_first
        ],
        hidden_by_profile=len(reasons),
        hidden_reasons=list(dict.fromkeys(reasons))[:3],
        closed_restaurants=sorted(closed.values(), key=lambda r: r.id),
        hint=None if best_first else NOTHING_FOUND,
    )


NOTHING_FOUND = (
    "Nothing available matches every filter. The query only matches words in dish, restaurant and cuisine names. "
    "Try again with a shorter query or none, or relax one filter, and tell the user what you relaxed."
)


def _read_describing_words(filters: SearchFilters) -> SearchFilters:
    """Turn words such as "spicy" or "veg" in the query into filters. Filters given explicitly win."""
    if not filters.query:
        return filters
    words = _words(filters.query)
    changes: dict = {}
    if words & SPICY_WORDS and filters.min_spice is None:
        changes["min_spice"] = 3
    if words & MILD_WORDS and filters.max_spice is None:
        changes["max_spice"] = 1
    if words & VEG_WORDS and not words & {"non", "nonveg"}:
        changes["veg_only"] = True
    if "jain" in words:
        changes["jain_only"] = True
    names = words - SPICY_WORDS - MILD_WORDS - VEG_WORDS - IGNORED_WORDS - {"jain"}
    return filters.model_copy(update={**changes, "query": " ".join(sorted(names)) or None})


def menu(session: Session, user: User, restaurant_id: str) -> Menu:
    """The full menu. Blocked dishes are shown, with the reason, so an assistant can explain."""
    restaurant = session.get(Restaurant, restaurant_id.strip().upper())
    if restaurant is None:
        raise ServiceError("not_found", f"There is no restaurant with id {restaurant_id!r}.")
    km = _distance(user, restaurant)
    dishes = []
    for dish in sorted(restaurant.dishes, key=lambda d: d.id):
        reason = why_blocked(user, dish)
        details = _dish_result(dish, km).model_dump()
        dishes.append(MenuDish(**details, allowed=reason is None, blocked_reason=reason))
    return Menu(restaurant=_restaurant_info(user, restaurant), dishes=dishes)


def _matches(dish: DishResult, restaurant: Restaurant, f: SearchFilters) -> bool:
    if f.query and not _words(f.query) <= _words(f"{dish.name} {restaurant.name} {restaurant.cuisine}"):
        return False
    return (
        (f.cuisine is None or restaurant.cuisine.lower() == f.cuisine.strip().lower())
        and (not f.veg_only or dish.veg_type == "veg")
        and (not f.jain_only or (dish.veg_type == "veg" and dish.jain_friendly))
        and (f.max_price is None or dish.price <= f.max_price)
        and (f.min_rating is None or restaurant.rating >= f.min_rating)
        and (f.max_eta_minutes is None or dish.eta_minutes <= f.max_eta_minutes)
        and (f.min_spice is None or dish.spice_level >= f.min_spice)
        and (f.max_spice is None or dish.spice_level <= f.max_spice)
    )


def _words(text: str) -> set[str]:
    """Whole words, ignoring case and a final "s", so "biryanis" finds "Biryani"."""
    return {word.removesuffix("s") for word in re.findall(r"\w+", text.lower())}


def _distance(user: User, restaurant: Restaurant) -> float:
    return distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)


def _dish_result(dish: Dish, km: float) -> DishResult:
    return DishResult(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        rating=dish.rating,
        prep_minutes=dish.prep_minutes,
        eta_minutes=eta_minutes(dish.prep_minutes, km),
    )


def _restaurant_info(user: User, r: Restaurant) -> RestaurantInfo:
    return RestaurantInfo(
        id=r.id,
        name=r.name,
        city=r.city_name,
        cuisine=r.cuisine,
        description=r.description,
        rating=r.rating,
        price_band=r.price_band,
        open_hours=r.open_hours,
        is_open=r.is_open,
        distance_km=round(_distance(user, r), 1),
    )
