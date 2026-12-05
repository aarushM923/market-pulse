"""Database engine, sessions and a portable "upsert" helper."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from marketpulse.config import get_settings


@lru_cache
def get_engine(url: str | None = None) -> Engine:
    return create_engine(url or get_settings().database_url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    """Open a session, commit if the block succeeds, roll back if it raises."""
    factory = make_session_factory(engine or get_engine())
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def upsert(
    session: Session,
    table: Any,  # a SQLAlchemy Table, e.g. Observation.__table__
    rows: Sequence[dict[str, Any]],
    key_columns: Sequence[str],
    chunk_size: int = 1000,
) -> int:
    """Insert rows, or overwrite the existing row when the key already exists.

    This is "INSERT ... ON CONFLICT (key) DO UPDATE" in SQL. Postgres is the real
    database; SQLite is only used by fast unit tests. Both support the same syntax.
    Returns the number of rows sent.
    """
    if not rows:
        return 0
    dialect = session.get_bind().dialect.name
    insert_fn: Any = pg_insert if dialect == "postgresql" else sqlite_insert
    update_columns = [c for c in rows[0] if c not in key_columns]
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        stmt = insert_fn(table).values(list(chunk))
        if update_columns:
            # `excluded` is the row we tried to insert; copy its values over the old row.
            stmt = stmt.on_conflict_do_update(
                index_elements=list(key_columns),
                set_={c: stmt.excluded[c] for c in update_columns},
            )
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=list(key_columns))
        session.execute(stmt)
    # The statement bypassed SQLAlchemy's in-memory copies of rows; mark them stale so the
    # next read fetches the new values from the database.
    session.expire_all()
    return len(rows)


def series_values(session: Session, series_id: str) -> dict[dt.date, float]:
    """Every stored value of one FRED series as {date: value}, skipping missing values."""
    from marketpulse.models import Observation  # imported here: models does not need db

    rows = session.execute(
        select(Observation.date, Observation.value).where(Observation.series_id == series_id)
    )
    return {d: v for d, v in rows if v is not None}
