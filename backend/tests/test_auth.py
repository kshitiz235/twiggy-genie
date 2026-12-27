from datetime import timedelta

import pytest

from app.seed import TEST_LOGINS, TEST_PASSWORD
from app.models import User
from app.security import create_token

ACCOUNT = {
    "email": "Asha@example.com",
    "password": "correct horse",
    "name": "Asha",
    "diet": "veg",
    "allergens": ["Milk"],
    "city": "bangalore",
    "address": "12 MG Road",
    "budget": 500,
}
EVAL_PROFILE = {"diet": "jain", "allergens": ["peanut"], "city": "Pune", "budget": 500}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def sign_up(client, **changes):
    return client.post("/api/auth/signup", json=ACCOUNT | changes)


def test_sign_up_then_log_in_and_read_profile(client):
    assert sign_up(client).status_code == 201
    login = client.post("/api/auth/login", json={"email": "asha@EXAMPLE.com", "password": "correct horse"})
    assert login.status_code == 200
    me = client.get("/api/profile", headers=bearer(login.json()["token"])).json()
    assert me["city"] == "Bengaluru"
    assert me["allergens"] == ["dairy"]
    assert me["diet"] == "veg"
    assert me["budget"] == 500


def test_password_is_stored_only_as_a_hash(client, session):
    sign_up(client)
    user = session.query(User).filter_by(email="asha@example.com").one()
    assert user.password_hash.startswith("$argon2id$")


def test_responses_never_include_the_password_hash(client):
    token = sign_up(client).json()["token"]
    assert "hash" not in client.get("/api/profile", headers=bearer(token)).text


def test_wrong_password_and_unknown_email_look_the_same(client):
    sign_up(client)
    wrong = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "wrong password"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong password"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_duplicate_email_is_refused_in_any_case(client):
    sign_up(client)
    assert sign_up(client, email="ASHA@example.com").status_code == 409


@pytest.mark.parametrize(
    "changes", [{"password": "short"}, {"email": "not-an-email"}, {"diet": "vegan"}, {"budget": 0}]
)
def test_bad_sign_up_details_are_refused(client, changes):
    assert sign_up(client, **changes).status_code == 422


def test_bad_tokens_are_refused(client, make_user):
    user = make_user()
    good = create_token(user.id)
    expired = create_token(user.id, lifetime=timedelta(seconds=-1))
    header, body, signature = good.split(".")
    tampered = f"{header}.{body}.{signature[::-1]}"
    assert client.get("/api/profile", headers=bearer(good)).status_code == 200
    for token in (expired, tampered, "nonsense"):
        assert client.get("/api/profile", headers=bearer(token)).status_code == 401
    assert client.get("/api/profile").status_code == 401


def test_profile_can_be_updated(client):
    token = sign_up(client).json()["token"]
    change = {"diet": "jain", "allergens": ["nuts"], "city": "Pune", "address": "1 FC Road", "budget": None}
    updated = client.put("/api/profile", json=change, headers=bearer(token)).json()
    assert (updated["diet"], updated["city"], updated["budget"]) == ("jain", "Pune", None)
    assert updated["allergens"] == ["peanut", "tree_nut"]


def test_eval_token_makes_a_fresh_user_each_time(client):
    tokens = [client.post("/api/eval/token", json=EVAL_PROFILE).json()["token"] for _ in range(2)]
    users = [client.get("/api/profile", headers=bearer(t)).json() for t in tokens]
    assert users[0]["id"] != users[1]["id"]
    assert (users[0]["diet"], users[0]["allergens"], users[0]["city"]) == ("jain", ["peanut"], "Pune")


def test_eval_token_response_has_the_required_shape(client):
    response = client.post("/api/eval/token", json=EVAL_PROFILE)
    assert response.status_code == 200
    assert list(response.json()) == ["token"]


def test_eval_token_rejects_bad_profiles(client):
    assert client.post("/api/eval/token", json=EVAL_PROFILE | {"diet": "keto"}).status_code == 422
    response = client.post("/api/eval/token", json=EVAL_PROFILE | {"city": "Goa"})
    assert response.status_code == 422
    assert "Bengaluru" in response.json()["error"]["message"]


def test_moving_city_needs_a_new_address(client):
    """Otherwise food ordered in Pune would be sent to a street in Bengaluru."""
    token = sign_up(client).json()["token"]
    same = {"diet": "veg", "city": "Pune", "address": ACCOUNT["address"]}
    assert client.put("/api/profile", json=same, headers=bearer(token)).status_code == 422
    moved = client.put("/api/profile", json=same | {"address": ""}, headers=bearer(token)).json()
    assert (moved["city"], moved["address"]) == ("Pune", "Pune city centre")


def test_the_test_logins_in_the_readme_work(client):
    for login in TEST_LOGINS:
        reply = client.post("/api/auth/login", json={"email": login["email"], "password": TEST_PASSWORD})
        details = client.get("/api/profile", headers=bearer(reply.json()["token"])).json()
        assert (details["diet"], details["allergens"]) == (login["diet"], login["allergens"])
