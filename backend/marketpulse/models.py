"""Database tables (SPEC section 6), defined with SQLAlchemy 2.x typed mappings.

Each class is one table; each `Mapped[...]` attribute is one column.
All timestamps are stored in UTC (timezone=True).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# JSONB on Postgres, plain JSON on SQLite (used only in fast unit tests).
JsonType = JSON().with_variant(JSONB(), "postgresql")
# NUMERIC in the database, returned to Python as float instead of Decimal.
Num = Numeric(asdecimal=False)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Base(DeclarativeBase):
    pass


class Series(Base):
    """One FRED series, for example DGS2."""

    __tablename__ = "series"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    units: Mapped[str] = mapped_column(Text)
    frequency: Mapped[str] = mapped_column(String(1))  # D, W, M, Q
    last_fetched_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Observation(Base):
    """One value of one series on one date. FRED's "." (missing) is stored as NULL."""

    __tablename__ = "observations"

    series_id: Mapped[str] = mapped_column(ForeignKey("series.id"), primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    value: Mapped[float | None] = mapped_column(Num, nullable=True)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FomcStatement(Base):
    """One FOMC policy statement. meeting_date is the day the statement was released."""

    __tablename__ = "fomc_statements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_date: Mapped[dt.date] = mapped_column(Date, unique=True)
    release_datetime: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    is_scheduled: Mapped[bool] = mapped_column(Boolean)
    url: Mapped[str] = mapped_column(Text)
    raw_html: Mapped[str] = mapped_column(Text)
    clean_text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    scraped_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ToneScore(Base):
    """An LLM's tone score for one statement. status is 'ok' or 'failed'."""

    __tablename__ = "tone_scores"
    __table_args__ = (
        UniqueConstraint("statement_id", "model", "prompt_version", "run_index"),
        CheckConstraint("score IS NULL OR (score >= -1 AND score <= 1)", name="score_range"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    statement_id: Mapped[int] = mapped_column(ForeignKey("fomc_statements.id"))
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    run_index: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    score: Mapped[float | None] = mapped_column(Num, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Num, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rate_decision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    raw_response: Mapped[Any] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BacktestResult(Base):
    __tablename__ = "backtest_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    params: Mapped[Any] = mapped_column(JsonType)
    metrics: Mapped[Any] = mapped_column(JsonType)
    rows: Mapped[Any] = mapped_column(JsonType)


class TaylorMonthly(Base):
    __tablename__ = "taylor_monthly"

    month: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    core_pce_yoy: Mapped[float] = mapped_column(Num)
    unemployment: Mapped[float] = mapped_column(Num)
    u_star: Mapped[float] = mapped_column(Num)
    # True when NROU had no value for this quarter and the last one was carried forward.
    u_star_carried: Mapped[bool] = mapped_column(Boolean, default=False)
    taylor_rate: Mapped[float] = mapped_column(Num)
    actual_rate: Mapped[float | None] = mapped_column(Num, nullable=True)
    gap: Mapped[float | None] = mapped_column(Num, nullable=True)


class CurveAlert(Base):
    __tablename__ = "curve_alerts"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    spread_bps: Mapped[float] = mapped_column(Num)
    change_bps: Mapped[float] = mapped_column(Num)
    kind: Mapped[str] = mapped_column(Text)  # comma-separated: big_move, inversion, uninversion
    notified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    channel: Mapped[str | None] = mapped_column(String(16))


# --------------------------------------------------------------------------- quant extensions


class CurvePcaRun(Base):
    """One fit of the yield-curve PCA (SPEC 8.5): loadings, explained variance, event tests."""

    __tablename__ = "curve_pca_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    params: Mapped[Any] = mapped_column(JsonType)
    loadings: Mapped[Any] = mapped_column(JsonType)
    explained_variance: Mapped[Any] = mapped_column(JsonType)
    metrics: Mapped[Any] = mapped_column(JsonType)


class CurveFactor(Base):
    """Daily level, slope and curvature scores in bps from the latest PCA run."""

    __tablename__ = "curve_factors"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    pca_run_id: Mapped[int] = mapped_column(ForeignKey("curve_pca_runs.id"))
    level: Mapped[float] = mapped_column(Num)
    slope: Mapped[float] = mapped_column(Num)
    curvature: Mapped[float] = mapped_column(Num)


class DictionaryScore(Base):
    """Word-count tone score for one statement (SPEC 8.6): (hawkish - dovish) / total."""

    __tablename__ = "dictionary_scores"
    __table_args__ = (UniqueConstraint("statement_id", "dict_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    statement_id: Mapped[int] = mapped_column(ForeignKey("fomc_statements.id"))
    dict_version: Mapped[str] = mapped_column(String(16))
    hawkish_count: Mapped[int] = mapped_column(Integer)
    dovish_count: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Num)
    matched_terms: Mapped[Any] = mapped_column(JsonType)  # {"term": count}


class BaselineRun(Base):
    """One comparison of the dictionary score with the LLM score (SPEC 8.6)."""

    __tablename__ = "baseline_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    params: Mapped[Any] = mapped_column(JsonType)
    metrics: Mapped[Any] = mapped_column(JsonType)


class TaylorEstimate(Base):
    """One estimated Taylor rule (SPEC 8.7) for one sample: full, ex_zlb, a chair, or one
    rolling window (window_end set). Rebuilt in full on every run."""

    __tablename__ = "taylor_estimates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sample: Mapped[str] = mapped_column(String(16))
    window_end: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    params: Mapped[Any] = mapped_column(JsonType)
    coefficients: Mapped[Any] = mapped_column(JsonType)
    metrics: Mapped[Any] = mapped_column(JsonType)
