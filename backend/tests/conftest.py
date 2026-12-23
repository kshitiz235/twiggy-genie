"""Shared test setup. By default each test session uses its own temporary SQLite file."""
import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.db import make_engine
from app.models import Base
from app.seed import seed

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
