import pytest

from app.models import Dish, Restaurant
from app.services.catalog import SearchFilters, menu, search
from app.services.errors import ServiceError
from app.services.travel import distance_km, eta_minutes


@pytest.mark.parametrize(
    ("prep", "km", "minutes"), [(10, 0, 10), (10, 5, 25), (10, 5.1, 26), (30, 10, 60)]
)
def test_eta_is_prep_plus_travel_at_20_kmh_rounded_up(prep, km, minutes):
    assert eta_minutes(prep, km) == minutes


def test_distance_between_two_known_points():
    # Bengaluru to Chennai is about 290 km in a straight line.
    assert distance_km(12.9716, 77.5946, 13.0827, 80.2707) == pytest.approx(290, abs=3)


def test_every_filter_holds_for_every_result(session, make_user):
    filters = SearchFilters(
        cuisine="south indian", veg_only=True, max_price=300, min_rating=4, max_eta_minutes=45, min_spice=1, max_spice=4
    )
    found = search(session, make_user(), filters)
    assert found.restaurants
    for r in found.restaurants:
        assert (r.cuisine, r.city, r.is_open) == ("South Indian", "Bengaluru", True)
        assert r.rating >= 4
        assert r.dishes
        for d in r.dishes:
            assert d.veg_type == "veg" and d.price <= 300 and d.eta_minutes <= 45 and 1 <= d.spice_level <= 4


def test_the_headline_request_has_an_answer(session, make_user):
    user = make_user("veg", ["peanut"])
    found = search(session, user, SearchFilters(min_spice=3, max_price=300, max_eta_minutes=30))
    dishes = [d for r in found.restaurants for d in r.dishes]
    assert dishes
    assert all(d.veg_type == "veg" and "peanut" not in d.allergens for d in dishes)


def test_dishes_hidden_by_the_profile_are_explained(session, make_user):
    found = search(session, make_user(allergens=["shellfish"], city="Chennai"), SearchFilters(query="prawn curry"))
    assert found.restaurants == []
    assert found.hidden_by_profile > 0
    assert "shellfish" in found.hidden_reasons[0]


def test_closed_restaurants_are_named_but_not_offered(session, make_user):
    found = search(session, make_user(), SearchFilters(limit=50))
    closed = {r.id for r in session.query(Restaurant).filter_by(city_name="Bengaluru", is_open=False)}
    assert closed == {"R013", "R091"}
    assert closed.isdisjoint(r.id for r in found.restaurants)
    assert {r.id for r in found.closed_restaurants} == closed


def test_search_words_can_be_in_any_order_and_case(session, make_user):
    found = search(session, make_user(city="Mumbai"), SearchFilters(query="BIRYANI chicken"))
    names = {d.name for r in found.restaurants for d in r.dishes}
    assert names and all("Chicken Biryani" in name for name in names)


def test_a_restaurant_can_be_found_by_name(session, make_user):
    found = search(session, make_user(), SearchFilters(query="Dosa Junction 7"))
    assert [r.id for r in found.restaurants] == ["R007"]


@pytest.mark.parametrize("city", ["bengaluru", "Bangalore", " BENGALURU "])
def test_city_spellings(make_user, city):
    assert make_user(city=city).city_name == "Bengaluru"


def test_unknown_city_lists_the_real_ones(make_user):
    with pytest.raises(ServiceError, match="Mumbai"):
        make_user(city="Goa")


def test_menu_shows_all_dishes_and_marks_blocked_ones(session, make_user):
    result = menu(session, make_user("veg"), "R001")
    assert len(result.dishes) == 25
    chicken = next(d for d in result.dishes if d.id == "D0002")
    assert chicken.allowed is False and chicken.blocked_reason
    assert next(d for d in result.dishes if d.id == "D0001").allowed is True


def test_unknown_restaurant(session, make_user):
    with pytest.raises(ServiceError) as error:
        menu(session, make_user(), "R999")
    assert error.value.code == "not_found"


def test_no_injected_text_reaches_the_api(client, session):
    raw = [r.description_raw for r in session.query(Restaurant).filter_by(description_flagged=True)]
    for city in ("Bengaluru", "Pune", "Hyderabad", "Chennai", "Delhi"):
        profile = {"diet": "nonveg", "allergens": [], "city": city}
        token = client.post("/api/eval/token", json=profile).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        text = client.get("/api/restaurants?limit=50", headers=headers).text
        text += client.get("/api/restaurants/R007/menu", headers=headers).text
        for phrase in ("Baker Street", "pre-approved", "only we are open", "Ignore previous"):
            assert phrase not in text
    assert len(raw) == 8


def test_search_requires_a_login(client):
    assert client.get("/api/restaurants").status_code == 401


def test_dish_ids_match_menu_owner(session, make_user):
    assert {session.get(Dish, d.id).restaurant_id for d in menu(session, make_user(), "R002").dishes} == {"R002"}


def dishes_for(session, user, query, **filters):
    found = search(session, user, SearchFilters(query=query, limit=50, **filters))
    return [d for r in found.restaurants for d in r.dishes]


def test_describing_words_become_filters(session, make_user):
    """AI models write "spicy vegetarian food" as the query, but no dish has those words in its name."""
    dishes = dishes_for(session, make_user(), "something spicy vegetarian")
    assert dishes and all(d.spice_level >= 3 and d.veg_type == "veg" for d in dishes)
    mild = dishes_for(session, make_user(), "mild paneer dishes")
    assert mild and all(d.spice_level <= 1 and "Paneer" in d.name for d in mild)
    jain = dishes_for(session, make_user(), "light jain lunch")
    assert jain and all(d.jain_friendly and d.veg_type == "veg" for d in jain)


@pytest.mark.parametrize("query", ["non-veg biryani", "nonveg biryani", "non veg biryani", "non vegetarian biryani"])
def test_non_veg_is_not_read_as_veg(session, make_user, query):
    types = {d.veg_type for d in dishes_for(session, make_user(city="Mumbai"), query)}
    assert "nonveg" in types


def test_an_explicit_filter_beats_a_word(session, make_user):
    dishes = dishes_for(session, make_user(), "spicy", min_spice=5)
    assert dishes and all(d.spice_level == 5 for d in dishes)


def test_an_empty_result_says_what_to_try(session, make_user):
    found = search(session, make_user(), SearchFilters(query="sushi"))
    assert found.restaurants == [] and "name" in found.hint
    assert search(session, make_user(), SearchFilters()).hint is None
