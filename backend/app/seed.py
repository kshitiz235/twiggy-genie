"""Loads the Twiggy dataset and the test logins. Safe to run again: rows that already exist are left alone.

Run with:  python -m app.seed
"""
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import make_engine
from app.models import Base, City, Dish, Restaurant, User
from app.services import profile

# Public on purpose, so reviewers can log in. They are listed in the README and hold no real data.
TEST_PASSWORD = "twiggy-demo-2026"
TEST_LOGINS = [
    {"email": "veg@twiggy.example", "name": "Veg Tester", "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru",
     "budget": 500},
    {"email": "nonveg@twiggy.example", "name": "Nonveg Tester", "diet": "nonveg", "allergens": ["shellfish"],
     "city": "Chennai"},
]  # fmt: skip


def safe_description(raw: str, cuisine: str, city: str) -> str:
    """Return the known-good sentence if the text starts with it, otherwise nothing.

    This is an allowlist. Searching for bad phrases ("ignore previous instructions")
    would miss any injection that is worded differently or in another language.
    """
    expected = f"{cuisine} favourites in {city}, cooked fresh."
    return expected if raw.startswith(expected) else ""


def seed(session: Session, data_dir: Path) -> None:
    restaurants = _read(data_dir / "restaurants.json")
    dishes = _read(data_dir / "dishes.json")

    # Parents before children, because each foreign key must point at an existing row.
    _add_missing(session, City, "name", _city_rows(restaurants))
    _add_missing(session, Restaurant, "id", [_restaurant_row(r) for r in restaurants])
    _add_missing(session, Dish, "id", dishes)
    for login in TEST_LOGINS:
        if session.scalar(select(User).where(User.email == login["email"])) is None:
            profile.sign_up(session, profile.SignUpInput(**login, password=TEST_PASSWORD))
    session.commit()


def _read(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _city_rows(restaurants: list[dict]) -> list[dict]:
    """A city's centre is the average position of its restaurants."""
    by_city = defaultdict(list)
    for r in restaurants:
        by_city[r["city"]].append(r)
    return [
        {
            "name": city,
            "center_lat": mean(r["lat"] for r in group),
            "center_lng": mean(r["lng"] for r in group),
        }
        for city, group in by_city.items()
    ]


def _restaurant_row(source: dict) -> dict:
    row = dict(source)
    raw = row.pop("description")
    row["city_name"] = row.pop("city")
    row["description"] = safe_description(raw, row["cuisine"], row["city_name"])
    row["description_raw"] = raw
    row["description_flagged"] = raw != row["description"]
    return row


def _add_missing(session: Session, model: type[Base], key: str, rows: list[dict]) -> None:
    existing = set(session.scalars(select(getattr(model, key))))
    session.add_all(model(**row) for row in rows if row[key] not in existing)
    session.flush()


if __name__ == "__main__":
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, settings.data_dir)
    print("Dataset loaded.")
