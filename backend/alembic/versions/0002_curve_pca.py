"""Tables for the yield-curve PCA (SPEC 8.5).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

JSONB = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
NUM = sa.Numeric()
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "curve_pca_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_at", TS, nullable=False),
        sa.Column("params", JSONB, nullable=False),
        sa.Column("loadings", JSONB, nullable=False),
        sa.Column("explained_variance", JSONB, nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
    )
    op.create_table(
        "curve_factors",
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("pca_run_id", sa.Integer(), sa.ForeignKey("curve_pca_runs.id"), nullable=False),
        sa.Column("level", NUM, nullable=False),
        sa.Column("slope", NUM, nullable=False),
        sa.Column("curvature", NUM, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("curve_factors")
    op.drop_table("curve_pca_runs")
