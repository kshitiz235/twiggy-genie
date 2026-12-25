from datetime import UTC, datetime, timedelta
from threading import Barrier, Thread

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Dish, Order, OrderPreview, Restaurant, User
from app.services import cart, orders, profile
from app.services.errors import ServiceError

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


@pytest.fixture
def ready(session, make_user):
    """A user with one dish (343 rupees) in the cart and a fresh preview."""

    def make(quantity=1, **details):
        user = make_user(**details)
        cart.add_item(session, user, "D0001", quantity)
        return user, orders.preview(session, user)

    return make


def refused(code, session, user, confirmation_id, **kwargs):
    with pytest.raises(ServiceError) as error:
        orders.place(session, user, confirmation_id, **kwargs)
    assert error.value.code == code
    assert session.scalar(select(func.count()).select_from(Order).where(Order.user_id == user.id)) == 0


def test_a_confirmed_order_is_placed_and_empties_the_cart(session, ready):
    user, preview = ready(2)
    result = orders.place(session, user, preview.confirmation_id)
    assert result.status == "placed"
    assert (result.order.total, result.order.status) == (686, "PLACED")
    assert cart.view(session, user).items == []


def test_empty_cart_cannot_be_previewed(session, make_user):
    with pytest.raises(ServiceError) as error:
        orders.preview(session, make_user())
    assert error.value.code == "empty_cart"


@pytest.mark.parametrize("fake", ["", "yes", "confirmed", "0" * 32])
def test_made_up_ids_are_refused(session, ready, fake):
    user, _ = ready()
    refused("invalid_confirmation", session, user, fake)


def test_another_users_id_looks_like_a_made_up_one(session, ready):
    _, preview = ready()
    other, _ = ready()
    refused("invalid_confirmation", session, other, preview.confirmation_id)


def test_expired_id_is_refused(session, ready):
    user, preview = ready()
    session.get(OrderPreview, preview.confirmation_id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
    refused("confirmation_expired", session, user, preview.confirmation_id)


def test_an_id_works_once(session, ready):
    user, preview = ready()
    orders.place(session, user, preview.confirmation_id)
    cart.add_item(session, user, "D0001")
    with pytest.raises(ServiceError) as error:
        orders.place(session, user, preview.confirmation_id)
    assert error.value.code == "confirmation_used"


def test_changing_the_cart_cancels_the_id(session, ready):
    user, preview = ready()
    cart.add_item(session, user, "D0001")
    refused("cart_changed", session, user, preview.confirmation_id)


def test_changing_the_address_cancels_the_id(session, ready):
    user, preview = ready()
    user.address = "221B Baker Street"
    refused("cart_changed", session, user, preview.confirmation_id)


def test_new_allergy_after_preview_blocks_the_order_and_new_previews(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0003")
    preview = orders.preview(session, user)
    user.allergens = ["gluten"]
    refused("not_allowed", session, user, preview.confirmation_id)
    with pytest.raises(ServiceError):
        orders.preview(session, user)


def test_restaurant_closing_after_preview_blocks_the_order(session, ready):
    user, preview = ready()
    session.get(Restaurant, "R001").is_open = False
    refused("restaurant_closed", session, user, preview.confirmation_id)


def test_above_2000_is_always_asked_again_even_if_acknowledged_early(session, ready):
    user, preview = ready(6)  # 2,058 rupees
    assert preview.needs_extra_confirmation == ["above_2000"]
    first = orders.place(session, user, preview.confirmation_id, acknowledge=["above_2000"])
    assert (first.status, first.order) == ("needs_confirmation", None)
    second = orders.place(session, user, preview.confirmation_id)
    assert second.status == "needs_confirmation"
    third = orders.place(session, user, preview.confirmation_id, acknowledge=["above_2000"])
    assert third.status == "placed"


@pytest.mark.parametrize(("price", "asked"), [(2000, []), (2001, ["above_2000"])])
def test_the_2000_limit_is_exact(session, make_user, price, asked):
    session.get(Dish, "D0001").price = price
    user = make_user()
    cart.add_item(session, user, "D0001")
    assert orders.preview(session, user).needs_extra_confirmation == asked


def test_over_budget_is_asked_again(session, ready):
    user, preview = ready(2, budget=500)
    assert preview.needs_extra_confirmation == ["over_budget"]
    assert orders.place(session, user, preview.confirmation_id).status == "needs_confirmation"
    placed = orders.place(session, user, preview.confirmation_id, acknowledge=["over_budget"])
    assert placed.status == "placed"


def test_every_reason_must_be_acknowledged(session, ready):
    user, preview = ready(6, budget=500)
    orders.place(session, user, preview.confirmation_id)
    half = orders.place(session, user, preview.confirmation_id, acknowledge=["above_2000"])
    assert half.status == "needs_confirmation"
    both = orders.place(session, user, preview.confirmation_id, acknowledge=["above_2000", "over_budget"])
    assert both.status == "placed"


def test_the_database_refuses_a_second_order_for_one_id(session, ready):
    user, preview = ready()
    first = orders.place(session, user, preview.confirmation_id).order
    row = session.get(Order, first.order_id)
    copy = Order(
        id="COPY", confirmation_id=row.confirmation_id, user_id=user.id, restaurant_id=row.restaurant_id,
        total=1, eta_minutes=1, delivery_address="x", placed_at=NOW,
    )  # fmt: skip
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(copy)


def test_two_calls_at_the_same_moment_make_one_order(engine):
    with Session(engine) as session:
        details = profile.ProfileInput(diet="nonveg", city="Bengaluru")
        user_id = profile.create_user(session, details).id
        user = session.get(User, user_id)
        cart.add_item(session, user, "D0001")
        confirmation_id = orders.preview(session, user).confirmation_id
        session.commit()

    start, results = Barrier(5), []

    def attempt():
        with Session(engine) as session:
            start.wait()
            try:
                user = session.get(User, user_id)
                results.append(orders.place(session, user, confirmation_id).status)
                session.commit()
            except ServiceError as error:
                results.append(error.code)

    threads = [Thread(target=attempt) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["confirmation_used"] * 4 + ["placed"]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).where(Order.user_id == user_id)) == 1


@pytest.mark.parametrize(
    ("seconds", "status"),
    [(0, "PLACED"), (29, "PLACED"), (30, "ACCEPTED"), (119, "ACCEPTED"), (120, "PREPARING"),
     (299, "PREPARING"), (300, "OUT_FOR_DELIVERY"), (599, "OUT_FOR_DELIVERY"), (600, "DELIVERED"), (99999, "DELIVERED")],
)  # fmt: skip
def test_status_moves_with_time(seconds, status):
    assert orders.status_at(NOW, NOW + timedelta(seconds=seconds), None) == status


def test_cancelled_stays_cancelled():
    assert orders.status_at(NOW, NOW + timedelta(hours=1), NOW) == "CANCELLED"


@pytest.mark.parametrize(("age", "allowed"), [(0, True), (60, True), (150, False), (400, False), (900, False)])
def test_cancel_only_before_cooking_starts(session, ready, age, allowed):
    user, preview = ready()
    order_id = orders.place(session, user, preview.confirmation_id).order.order_id
    session.get(Order, order_id).placed_at = datetime.now(UTC) - timedelta(seconds=age)
    if allowed:
        assert orders.cancel(session, user, order_id).status == "CANCELLED"
        assert orders.track(session, user, order_id).status == "CANCELLED"
    else:
        with pytest.raises(ServiceError) as error:
            orders.cancel(session, user, order_id)
        assert error.value.code == "too_late_to_cancel"


def test_orders_are_private(session, ready, make_user):
    user, preview = ready()
    order_id = orders.place(session, user, preview.confirmation_id).order.order_id
    for action in (orders.track, orders.cancel):
        with pytest.raises(ServiceError) as error:
            action(session, make_user(), order_id)
        assert error.value.code == "not_found"


def test_tracking_without_an_id_finds_the_latest(session, ready):
    user, preview = ready()
    order_id = orders.place(session, user, preview.confirmation_id).order.order_id
    assert orders.track(session, user).order_id == order_id


def test_a_menu_price_change_does_not_rewrite_history(session, ready):
    user, preview = ready()
    order_id = orders.place(session, user, preview.confirmation_id).order.order_id
    session.get(Dish, "D0001").price = 999
    assert orders.track(session, user, order_id).total == 343


def test_rest_routes_place_and_track(client):
    token = client.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Bengaluru"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/cart/items", json={"dish_id": "D0001"}, headers=headers).json()["total"] == 343
    assert client.get("/api/cart", headers=headers).json()["total"] == 343
    assert client.get("/api/orders/latest", headers=headers).json() is None
    preview = client.post("/api/orders/preview", headers=headers).json()
    placed = client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]}, headers=headers).json()
    order_id = placed["order"]["order_id"]
    assert client.get(f"/api/orders/{order_id}", headers=headers).json()["status"] == "PLACED"
    assert client.get("/api/orders/latest", headers=headers).json()["order_id"] == order_id
    assert client.post(f"/api/orders/{order_id}/cancel", headers=headers).json()["status"] == "CANCELLED"
    assert client.get("/api/orders/NOPE", headers=headers).status_code == 404
