"""Table for the estimated Taylor rule (SPEC 8.7).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "taylor_estimates",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_at", TS, nullable=False),
        sa.Column("sample", sa.String(16), nullable=False),
        sa.Column("window_end", sa.Date(), nullable=True),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("coefficients", JSONB, nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("taylor_estimates")
