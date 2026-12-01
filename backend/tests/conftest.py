"""Shared pytest fixtures.

Unit and API tests use an in-memory SQLite database: fast, no server needed.
Integration tests (tests/integration) use a real throwaway Postgres database instead.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from marketpulse.models import Base

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def engine() -> Iterator[Engine]:
    # StaticPool + check_same_thread=False lets FastAPI's test thread share the database.
    eng = create_engine(
        "sqlite+pysqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as s:
        yield s


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES
