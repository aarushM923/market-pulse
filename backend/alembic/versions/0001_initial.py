"""Create all tables from SPEC section 6.

Revision ID: 0001
Revises:
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
NUM = sa.Numeric()
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "series",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("units", sa.Text(), nullable=False),
        sa.Column("frequency", sa.String(1), nullable=False),
        sa.Column("last_fetched_at", TS, nullable=True),
    )
    op.create_table(
        "observations",
        sa.Column("series_id", sa.String(32), sa.ForeignKey("series.id"), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("value", NUM, nullable=True),
        sa.Column("fetched_at", TS, nullable=False),
    )
    op.create_table(
        "fomc_statements",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("meeting_date", sa.Date(), nullable=False, unique=True),
        sa.Column("release_datetime", TS, nullable=True),
        sa.Column("is_scheduled", sa.Boolean(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("raw_html", sa.Text(), nullable=False),
        sa.Column("clean_text", sa.Text(), nullable=False),
        sa.Column("text_sha256", sa.String(64), nullable=False),
        sa.Column("scraped_at", TS, nullable=False),
    )
    op.create_table(
        "tone_scores",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "statement_id", sa.Integer(), sa.ForeignKey("fomc_statements.id"), nullable=False
        ),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("run_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("score", NUM, nullable=True),
        sa.Column("confidence", NUM, nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("rate_decision", sa.String(16), nullable=True),
        sa.Column("raw_response", JSONB, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("statement_id", "model", "prompt_version", "run_index"),
        sa.CheckConstraint("score IS NULL OR (score >= -1 AND score <= 1)", name="score_range"),
    )
    op.create_table(
        "backtest_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_at", TS, nullable=False),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
        sa.Column("rows", JSONB, nullable=False),
    )
    op.create_table(
        "taylor_monthly",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("core_pce_yoy", NUM, nullable=False),
        sa.Column("unemployment", NUM, nullable=False),
        sa.Column("u_star", NUM, nullable=False),
        sa.Column("u_star_carried", sa.Boolean(), nullable=False),
        sa.Column("taylor_rate", NUM, nullable=False),
        sa.Column("actual_rate", NUM, nullable=True),
        sa.Column("gap", NUM, nullable=True),
    )
    op.create_table(
        "curve_alerts",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("spread_bps", NUM, nullable=False),
        sa.Column("change_bps", NUM, nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("notified_at", TS, nullable=True),
        sa.Column("channel", sa.String(16), nullable=True),
    )


def downgrade() -> None:
    for name in [
        "curve_alerts",
        "taylor_monthly",
        "backtest_results",
        "tone_scores",
        "fomc_statements",
        "observations",
        "series",
    ]:
        op.drop_table(name)
