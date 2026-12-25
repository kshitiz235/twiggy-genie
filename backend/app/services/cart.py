"""The shopping cart. Every change goes through add_item, so the safety rules cannot be skipped."""
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import CartItem, Dish, User
from app.services.errors import ServiceError
from app.services.rules import why_blocked
from app.services.travel import distance_km, eta_minutes

MAX_QUANTITY = 50
Mode = Literal["add", "set"]


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class CartView(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_city: str | None
    items: list[CartLine]
    total: int
    budget: int | None
    eta_minutes: int | None
    warnings: list[str]


def add_item(session: Session, user: User, dish_id: str, quantity: int = 1, mode: Mode = "add") -> CartView:
    """Add to a dish's quantity, or set it exactly. Setting 0 removes the dish."""
    lock_user(session, user)
    dish = session.get(Dish, dish_id.strip().upper())
    if dish is None:
        raise ServiceError("not_found", f"There is no dish with id {dish_id!r}.")
    items = load_items(session, user)
    existing = next((item for item in items if item.dish_id == dish.id), None)

    if mode == "set" and quantity == 0:
        if existing:
            session.delete(existing)
            session.flush()
        return view(session, user)

    if quantity < 1:
        raise ServiceError("bad_quantity", "Quantity must be at least 1. To remove a dish, set it to 0.")
    new_quantity = quantity + (existing.quantity if existing and mode == "add" else 0)
    if new_quantity > MAX_QUANTITY:
        raise ServiceError("bad_quantity", f"A cart can hold at most {MAX_QUANTITY} of one dish.")

    check_can_order(user, dish)
    other = next((i.dish.restaurant for i in items if i.dish.restaurant_id != dish.restaurant_id), None)
    if other:
        raise ServiceError(
            "different_restaurant",
            f"The cart already has food from {other.name}, and an order can only come from one restaurant. "
            "Ask the user before removing those dishes.",
        )

    if existing:
        existing.quantity = new_quantity
    else:
        session.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity))
    session.flush()
    return view(session, user)


def view(session: Session, user: User) -> CartView:
    items = load_items(session, user)
    if not items:
        return CartView(
            restaurant_id=None, restaurant_name=None, restaurant_city=None, items=[], total=0,
            budget=user.budget, eta_minutes=None, warnings=[],
        )  # fmt: skip
    restaurant = items[0].dish.restaurant
    total = sum(item.dish.price * item.quantity for item in items)
    km = distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)

    warnings = [reason for item in items if (reason := why_blocked(user, item.dish))]
    if not restaurant.is_open:
        warnings.append(f"{restaurant.name} is closed and cannot take this order.")
    if user.budget is not None and total > user.budget:
        warnings.append(f"The total of ₹{total} is over the user's budget of ₹{user.budget}.")
    if restaurant.city_name != user.city_name:
        warnings.append(f"{restaurant.name} is in {restaurant.city_name}, but the user is in {user.city_name}.")

    return CartView(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_city=restaurant.city_name,
        items=[
            CartLine(
                dish_id=item.dish_id,
                name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.dish.price,
                line_total=item.dish.price * item.quantity,
            )
            for item in items
        ],
        total=total,
        budget=user.budget,
        eta_minutes=eta_minutes(max(item.dish.prep_minutes for item in items), km),
        warnings=warnings,
    )


def check_can_order(user: User, dish: Dish) -> None:
    """The rules for one dish. Used on add, on preview and again on place."""
    reason = why_blocked(user, dish)
    if reason:
        raise ServiceError("not_allowed", reason)
    if not dish.restaurant.is_open:
        raise ServiceError("restaurant_closed", f"{dish.restaurant.name} is closed and cannot take orders.")


def load_items(session: Session, user: User) -> list[CartItem]:
    return list(
        session.scalars(
            select(CartItem)
            .where(CartItem.user_id == user.id)
            .order_by(CartItem.dish_id)
            .options(joinedload(CartItem.dish).joinedload(Dish.restaurant))
        )
    )


def lock_user(session: Session, user: User) -> None:
    """Make this user's other requests wait, so two cannot change one cart at the same moment."""
    session.flush()  # refresh re-reads the row, which would discard unsaved profile changes
    session.refresh(user, with_for_update=True)
