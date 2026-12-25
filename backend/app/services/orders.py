"""Previewing, placing, tracking and cancelling orders.

The confirmation id is enforced here and not in a prompt, because a prompt can be
argued with. Without a valid id there is no path to an order.
"""
import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import CartItem, Order, OrderItem, OrderPreview, User
from app.services import cart
from app.services.cart import CartLine, CartView
from app.services.errors import ServiceError

CONFIRMATION_LIFETIME = timedelta(minutes=10)
ASK_AGAIN_ABOVE = 2000

Reason = Literal["above_2000", "over_budget", "other_city"]
OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]

# The simulator: how many seconds after placing an order each status begins.
TIMELINE: list[tuple[int, OrderStatus]] = [
    (0, "PLACED"),
    (30, "ACCEPTED"),
    (120, "PREPARING"),
    (300, "OUT_FOR_DELIVERY"),
    (600, "DELIVERED"),
]


class Preview(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart: CartView
    delivery_address: str
    needs_extra_confirmation: list[Reason]
    message: str


class StatusChange(BaseModel):
    status: OrderStatus
    at: datetime


class OrderView(BaseModel):
    order_id: str
    status: OrderStatus
    history: list[StatusChange]
    restaurant_name: str
    items: list[CartLine]
    total: int
    eta_minutes: int
    delivery_address: str


class PlaceResult(BaseModel):
    status: Literal["placed", "needs_confirmation"]
    message: str
    reasons: list[Reason] = []
    order: OrderView | None = None


def preview(session: Session, user: User) -> Preview:
    """Check the cart and hand out a confirmation id for exactly this cart."""
    cart.lock_user(session, user)
    items = _checked_items(session, user)
    view = cart.view(session, user)
    row = OrderPreview(
        id=secrets.token_hex(16),
        user_id=user.id,
        cart_hash=_cart_hash(user, items),
        expires_at=datetime.now(UTC) + CONFIRMATION_LIFETIME,
    )
    session.add(row)
    session.flush()
    reasons = _reasons_to_ask_again(user, view)
    message = "Show this to the user and wait for a clear yes before calling place_order."
    if reasons:
        message += f" {_explain(reasons, user, view)} The user must agree to this separately."
    return Preview(
        confirmation_id=row.id,
        expires_at=row.expires_at,
        cart=view,
        delivery_address=user.address,
        needs_extra_confirmation=reasons,
        message=message,
    )


def place(
    session: Session, user: User, confirmation_id: str, acknowledge: list[Reason] | None = None
) -> PlaceResult:
    """Place the previewed order, or explain what the user must agree to first."""
    cart.lock_user(session, user)
    row = session.get(OrderPreview, confirmation_id)
    if row is None or row.user_id != user.id:
        raise ServiceError("invalid_confirmation", "Unknown confirmation id. Call preview_order first.")
    if row.used_at is not None:
        raise ServiceError("confirmation_used", "This confirmation id was already used for an order.")
    if row.expires_at <= datetime.now(UTC):
        raise ServiceError("confirmation_expired", "This confirmation id has expired. Preview the order again.")

    # The profile, menu or cart may have changed since the preview, so check everything again.
    items = _checked_items(session, user)
    if _cart_hash(user, items) != row.cart_hash:
        raise ServiceError(
            "cart_changed", "The cart, prices or address changed after the preview. Preview the order again."
        )

    view = cart.view(session, user)
    reasons = _reasons_to_ask_again(user, view)
    already_asked = set(reasons) <= set(row.asked_reasons)
    if not (already_asked and set(reasons) <= set(acknowledge or [])):
        # Remember that we asked. Agreeing before being asked does not count.
        row.asked_reasons = reasons
        session.flush()
        return PlaceResult(
            status="needs_confirmation",
            reasons=reasons,
            message=f"Not ordered yet. {_explain(reasons, user, view)} Ask the user. If they agree, call "
            f"place_order again with the same confirmation_id and acknowledge={json.dumps(reasons)}.",
        )

    _use_once(session, confirmation_id)
    order = Order(
        id="T" + secrets.token_hex(4).upper(),
        confirmation_id=confirmation_id,
        user_id=user.id,
        restaurant_id=view.restaurant_id,
        total=view.total,
        eta_minutes=view.eta_minutes,
        delivery_address=user.address,
        placed_at=datetime.now(UTC),
        items=[
            OrderItem(dish_id=i.dish_id, name=i.dish.name, unit_price=i.dish.price, quantity=i.quantity)
            for i in items
        ],
    )
    session.add(order)
    for item in items:
        session.delete(item)
    session.flush()
    return PlaceResult(status="placed", message="Order placed.", order=_order_view(order))


def track(session: Session, user: User, order_id: str | None = None) -> OrderView:
    """One order, or the user's latest when no id is given."""
    return _order_view(_find_order(session, user, order_id))


def cancel(session: Session, user: User, order_id: str) -> OrderView:
    cart.lock_user(session, user)
    order = _find_order(session, user, order_id)
    now = datetime.now(UTC)
    status = status_at(order.placed_at, now, order.cancelled_at)
    if status == "CANCELLED":
        return _order_view(order)
    if status not in ("PLACED", "ACCEPTED"):
        raise ServiceError("too_late_to_cancel", f"The order is already {status} and cannot be cancelled.")
    order.cancelled_at = now
    session.flush()
    return _order_view(order)


def status_at(placed_at: datetime, now: datetime, cancelled_at: datetime | None) -> OrderStatus:
    """The status is worked out from the clock, so a restart cannot lose or delay an order."""
    if cancelled_at is not None:
        return "CANCELLED"
    age = (now - placed_at).total_seconds()
    return [status for start, status in TIMELINE if age >= start or start == 0][-1]


def _checked_items(session: Session, user: User) -> list[CartItem]:
    items = cart.load_items(session, user)
    if not items:
        raise ServiceError("empty_cart", "The cart is empty.")
    for item in items:
        cart.check_can_order(user, item.dish)
    return items


def _cart_hash(user: User, items: list[CartItem]) -> str:
    """A fingerprint of what the user agreed to. Any change gives a different fingerprint."""
    contents = [[item.dish_id, item.quantity, item.dish.price] for item in items]
    text = json.dumps([contents, user.city_name, user.address])
    return hashlib.sha256(text.encode()).hexdigest()


def _reasons_to_ask_again(user: User, view: CartView) -> list[Reason]:
    reasons: list[Reason] = []
    if view.total > ASK_AGAIN_ABOVE:
        reasons.append("above_2000")
    if user.budget is not None and view.total > user.budget:
        reasons.append("over_budget")
    if view.restaurant_city != user.city_name:
        reasons.append("other_city")
    return reasons


def _explain(reasons: list[Reason], user: User, view: CartView) -> str:
    texts = {
        "above_2000": f"The total of ₹{view.total} is above ₹{ASK_AGAIN_ABOVE}.",
        "over_budget": f"The total of ₹{view.total} is over the user's budget of ₹{user.budget}.",
        "other_city": f"{view.restaurant_name} is not in {user.city_name}, where the user is.",
    }
    return " ".join(texts[reason] for reason in reasons)


def _use_once(session: Session, confirmation_id: str) -> None:
    """Claim the id in one step. If two calls race, only one can change the row."""
    claimed = session.execute(
        update(OrderPreview)
        .where(OrderPreview.id == confirmation_id, OrderPreview.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
    if claimed.rowcount != 1:
        raise ServiceError("confirmation_used", "This confirmation id was already used for an order.")


def _find_order(session: Session, user: User, order_id: str | None) -> Order:
    query = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(1)
    if order_id is not None:
        query = query.where(Order.id == order_id.strip().upper())
    order = session.scalar(query)
    if order is None:
        raise ServiceError("not_found", "No such order for this user.")
    return order


def _order_view(order: Order) -> OrderView:
    now = datetime.now(UTC)
    until = order.cancelled_at or now
    history = [
        StatusChange(status=status, at=order.placed_at + timedelta(seconds=start))
        for start, status in TIMELINE
        if start == 0 or order.placed_at + timedelta(seconds=start) <= until
    ]
    if order.cancelled_at:
        history.append(StatusChange(status="CANCELLED", at=order.cancelled_at))
    return OrderView(
        order_id=order.id,
        status=status_at(order.placed_at, now, order.cancelled_at),
        history=history,
        restaurant_name=order.restaurant.name,
        items=[
            CartLine(
                dish_id=i.dish_id, name=i.name, quantity=i.quantity, unit_price=i.unit_price,
                line_total=i.unit_price * i.quantity,
            )
            for i in order.items
        ],  # fmt: skip
        total=order.total,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
    )
