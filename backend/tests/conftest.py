"""Shared test setup. By default each test session uses its own temporary SQLite file."""
import os
import threading
import time
from pathlib import Path

os.environ["JWT_SECRET"] = "test-only-secret-that-is-long-enough"  # before app.config is imported

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import api
from app.api import get_session
from app.config import settings
from app.db import make_engine
from app.main import app
from app.models import Base
from app.seed import seed
from app.services import profile

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    """One seeded database, shared by all tests because seeding 3,000 dishes takes a moment."""
    default_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'test.db'}"
    engine = make_engine(os.environ.get("TEST_DATABASE_URL", default_url))
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed(session, DATA_DIR)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    """A session whose changes are undone after each test, so tests cannot affect each other."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def client(session):
    """Calls the real API, using the test's own session."""
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def make_user(session):
    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
        details = profile.ProfileInput(diet=diet, allergens=list(allergens), city=city, budget=budget)
        return profile.create_user(session, details)

    return make


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    """The whole application on a free port, with its own database."""
    old_url = settings.database_url
    own_file = f"sqlite:///{tmp_path_factory.mktemp('mcp') / 'mcp.db'}"
    settings.database_url = os.environ.get("TEST_DATABASE_URL", own_file)
    api.get_engine.cache_clear()
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the server failed to start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join()
    api.get_engine().dispose()
    api.get_engine.cache_clear()
    settings.database_url = old_url


@pytest.fixture
def new_token(base_url):
    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
        profile = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        return httpx.post(f"{base_url}/api/eval/token", json=profile).json()["token"]

    return make
