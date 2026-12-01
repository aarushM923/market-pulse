"""Shared FastAPI dependencies."""

from collections.abc import Iterator

from sqlalchemy.orm import Session

from marketpulse.db import get_engine, make_session_factory


def get_session() -> Iterator[Session]:
    """One database session per request; tests replace this with a SQLite session."""
    session = make_session_factory(get_engine())()
    try:
        yield session
    finally:
        session.close()
