import pytest

from app.models import Dish, Restaurant
from app.services import cart
from app.services.errors import ServiceError


def refused(code, *args, **kwargs):
    with pytest.raises(ServiceError) as error:
        cart.add_item(*args, **kwargs)
    assert error.value.code == code
    return error.value.message


def test_adding_twice_increases_the_quantity_and_total(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0001")
    view = cart.add_item(session, user, "d0001", 2)  # ids work in any case
    assert [(i.dish_id, i.quantity, i.line_total) for i in view.items] == [("D0001", 3, 1029)]
    assert (view.total, view.restaurant_id) == (1029, "R001")


def test_set_changes_and_removes(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0001", 3)
    assert cart.add_item(session, user, "D0001", 2, mode="set").items[0].quantity == 2
    assert cart.add_item(session, user, "D0001", 0, mode="set").items == []


def test_allergen_and_diet_are_refused_with_a_reason(session, make_user):
    # D0003 Rava Upma contains gluten and tree nut. D0002 is Chettinad Chicken.
    assert "tree nut" in refused("not_allowed", session, make_user(allergens=["cashew"]), "D0003")
    assert "vegetarian" in refused("not_allowed", session, make_user("veg"), "D0002")


def test_closed_restaurant_is_refused(session, make_user):
    dish = session.query(Dish).filter_by(restaurant_id="R013").first()
    refused("restaurant_closed", session, make_user(), dish.id)


def test_second_restaurant_is_refused_and_the_cart_kept(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0001")
    other = session.query(Dish).filter_by(restaurant_id="R007").first()
    assert "Chaat Hub 1" in refused("different_restaurant", session, user, other.id)
    assert [i.dish_id for i in cart.view(session, user).items] == ["D0001"]


@pytest.mark.parametrize("quantity", [0, -1, 51])
def test_bad_quantity_leaves_the_cart_unchanged(session, make_user, quantity):
    user = make_user()
    cart.add_item(session, user, "D0001", 2)
    refused("bad_quantity", session, user, "D0001", quantity)
    assert cart.view(session, user).items[0].quantity == 2


def test_adding_past_the_limit_is_refused(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0001", 30)
    refused("bad_quantity", session, user, "D0001", 30)
    assert cart.view(session, user).items[0].quantity == 30


def test_unknown_dish(session, make_user):
    refused("not_found", session, make_user(), "D9999")


def test_carts_are_private(session, make_user):
    asha, ravi = make_user(), make_user()
    cart.add_item(session, asha, "D0001")
    assert cart.view(session, ravi).items == []


def test_eta_uses_the_slowest_dish(session, make_user):
    user = make_user()
    quick = cart.add_item(session, user, "D0001").eta_minutes  # 10 minutes of prep
    slow = cart.add_item(session, user, "D0005").eta_minutes  # 30 minutes of prep
    assert slow == quick + 20


def test_over_budget_and_other_city_are_warned_about(session, make_user):
    view = cart.add_item(session, make_user(budget=300), "D0001")
    assert "budget" in view.warnings[0]
    view = cart.add_item(session, make_user(city="Mumbai"), "D0001")
    assert "Bengaluru" in view.warnings[0]


def test_a_dish_that_became_unsafe_is_flagged_in_the_cart(session, make_user):
    user = make_user()
    cart.add_item(session, user, "D0003")
    user.allergens = ["gluten"]
    assert any("gluten" in w for w in cart.view(session, user).warnings)


def test_restaurant_of_first_dish(session):
    assert session.get(Restaurant, "R001").name == "Chaat Hub 1"
