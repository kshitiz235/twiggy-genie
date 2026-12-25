"""Database connection."""
from sqlalchemy import Engine, create_engine, event


def make_engine(url: str) -> Engine:
    # Hosts hand out "postgres://" or "postgresql://" URLs; name the driver we installed.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url.removeprefix(prefix)

    # pool_pre_ping replaces connections the server has dropped while we were idle.
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        _make_sqlite_behave_like_postgres(engine)
    return engine


def _make_sqlite_behave_like_postgres(engine: Engine) -> None:
    """SQLite ignores foreign keys and has no row locks, so we run one transaction at a time."""

    @event.listens_for(engine, "connect")
    def on_connect(connection, _record):
        connection.isolation_level = None  # we send BEGIN ourselves, below
        connection.execute("PRAGMA foreign_keys = ON")

    @event.listens_for(engine, "begin")
    def on_begin(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")
