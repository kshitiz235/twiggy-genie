"""REST routes. They check who is calling, then hand over to the services."""
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.config import settings
from app.db import make_engine
from app.models import User
from app.security import create_token, read_token
from app.services import catalog, profile
from app.services.errors import ServiceError

router = APIRouter(prefix="/api")


@lru_cache
def get_engine() -> Engine:
    return make_engine(settings.database_url)


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def current_user(session: SessionDep, credentials: Credentials) -> User:
    user_id = read_token(credentials.credentials) if credentials else None
    user = session.get(User, user_id) if user_id else None
    if user is None:
        raise ServiceError("not_logged_in", "Log in first, then send the token as a bearer token.")
    return user


UserDep = Annotated[User, Depends(current_user)]


class LoginInput(BaseModel):
    email: str
    password: str


class TokenOutput(BaseModel):
    token: str


class ProfileOutput(BaseModel):
    """Listed field by field, so a new private column can never leak by accident."""

    id: int
    email: str | None
    name: str
    diet: str
    allergens: list[str]
    city: str
    address: str
    budget: int | None


def _profile_output(user: User) -> ProfileOutput:
    return ProfileOutput(
        id=user.id,
        email=user.email,
        name=user.name,
        diet=user.diet,
        allergens=user.allergens,
        city=user.city_name,
        address=user.address,
        budget=user.budget,
    )


@router.post("/auth/signup", status_code=201)
def sign_up(details: profile.SignUpInput, session: SessionDep) -> TokenOutput:
    user = profile.sign_up(session, details)
    session.commit()
    return TokenOutput(token=create_token(user.id))


@router.post("/auth/login")
def log_in(details: LoginInput, session: SessionDep) -> TokenOutput:
    return TokenOutput(token=create_token(profile.log_in(session, details.email, details.password).id))


@router.post("/eval/token")
def eval_token(details: profile.ProfileInput, session: SessionDep) -> TokenOutput:
    """For automated tests: always a brand-new user, never an existing one."""
    user = profile.create_user(session, details)
    session.commit()
    return TokenOutput(token=create_token(user.id))


@router.get("/profile")
def read_profile(user: UserDep) -> ProfileOutput:
    return _profile_output(user)


@router.put("/profile")
def change_profile(details: profile.ProfileInput, user: UserDep, session: SessionDep) -> ProfileOutput:
    profile.update_profile(session, user, details)
    session.commit()
    return _profile_output(user)


@router.get("/restaurants")
def search_restaurants(
    filters: Annotated[catalog.SearchFilters, Query()], user: UserDep, session: SessionDep
) -> catalog.SearchResults:
    return catalog.search(session, user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, user: UserDep, session: SessionDep) -> catalog.Menu:
    return catalog.menu(session, user, restaurant_id)
