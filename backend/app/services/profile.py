"""User accounts and profiles."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import City, User
from app.security import hash_password, verify_password
from app.services.errors import ServiceError

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ProfileInput(BaseModel):
    diet: Diet
    allergens: list[ShortText] = Field(default=[], max_length=30)
    city: ShortText
    address: ShortText = ""
    budget: int | None = Field(default=None, gt=0, le=1_000_000)


class SignUpInput(ProfileInput):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
        ),
    ]
    password: str = Field(min_length=8, max_length=128)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


def create_user(session: Session, details: ProfileInput, name: str = "Test user") -> User:
    """A user without a login, such as one made for an automated test."""
    user = User(name=name)
    _apply(session, user, details)
    session.add(user)
    session.flush()
    return user


def sign_up(session: Session, details: SignUpInput) -> User:
    user = User(name=details.name, email=details.email, password_hash=hash_password(details.password))
    _apply(session, user, details)
    try:
        with session.begin_nested():
            session.add(user)
    except IntegrityError:
        # The unique column decides, so two sign-ups at the same moment cannot both succeed.
        raise ServiceError("email_taken", "An account with this email already exists.") from None
    return user


def log_in(session: Session, email: str, password: str) -> User:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if not verify_password(password, user.password_hash if user else None):
        raise ServiceError("bad_login", "Wrong email or password.")
    return user


def update_profile(session: Session, user: User, details: ProfileInput) -> User:
    _apply(session, user, details)
    session.flush()
    return user


def _apply(session: Session, user: User, details: ProfileInput) -> None:
    city = find_city(session, details.city)
    moved = user.city_name is not None and user.city_name != city.name
    if moved and details.address == user.address:
        raise ServiceError("address_needed", f"Your address is still in {user.city_name}. Give one in {city.name}.")
    user.diet = details.diet
    user.allergens = normalise_allergens(details.allergens)
    user.city_name = city.name
    user.address = details.address or f"{city.name} city centre"
    user.lat, user.lng = city.center_lat, city.center_lng
    user.budget = details.budget


_CITY_ALIASES = {
    "bangalore": "bengaluru",
    "bombay": "mumbai",
    "new delhi": "delhi",
    "madras": "chennai",
    "poona": "pune",
}


def find_city(session: Session, name: str) -> City:
    wanted = name.strip().lower()
    wanted = _CITY_ALIASES.get(wanted, wanted)
    cities = {city.name.lower(): city for city in session.scalars(select(City).order_by(City.name))}
    if wanted not in cities:
        available = ", ".join(city.name for city in cities.values())
        raise ServiceError("unknown_city", f"Twiggy delivers in {available}.")
    return cities[wanted]


# Everyday words, mapped to the allergen names the dataset uses.
# "fish" is not in the dataset, so "seafood" keeps it and rules.py then refuses to guess.
_ALLERGEN_WORDS = {
    "milk": ["dairy"], "lactose": ["dairy"], "cheese": ["dairy"], "paneer": ["dairy"],
    "butter": ["dairy"], "ghee": ["dairy"], "curd": ["dairy"],
    "wheat": ["gluten"], "maida": ["gluten"],
    "soya": ["soy"], "soybean": ["soy"],
    "groundnut": ["peanut"], "nut": ["peanut", "tree_nut"],
    "cashew": ["tree_nut"], "almond": ["tree_nut"], "walnut": ["tree_nut"], "pistachio": ["tree_nut"],
    "prawn": ["shellfish"], "shrimp": ["shellfish"], "crab": ["shellfish"], "lobster": ["shellfish"],
    "seafood": ["fish", "shellfish"],
}  # fmt: skip


def normalise_allergens(words: list[str]) -> list[str]:
    found = set()
    for word in words:
        key = re.sub(r"[\s_-]+", "_", word.strip().lower())
        if key in ("", "none"):
            continue
        singular = key.removesuffix("s")
        found.update(_ALLERGEN_WORDS.get(key) or _ALLERGEN_WORDS.get(singular) or [singular])
    return sorted(found)
