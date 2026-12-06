"""Tables for the dictionary baseline (SPEC 8.6).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "dictionary_scores",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "statement_id", sa.Integer(), sa.ForeignKey("fomc_statements.id"), nullable=False
        ),
        sa.Column("dict_version", sa.String(16), nullable=False),
        sa.Column("hawkish_count", sa.Integer(), nullable=False),
        sa.Column("dovish_count", sa.Integer(), nullable=False),
        sa.Column("score", sa.Numeric(), nullable=False),
        sa.Column("matched_terms", JSONB, nullable=False),
        sa.UniqueConstraint("statement_id", "dict_version"),
    )
    op.create_table(
        "baseline_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_at", TS, nullable=False),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("baseline_runs")
    op.drop_table("dictionary_scores")
