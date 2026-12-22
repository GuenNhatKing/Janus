"""add thresholds to AI moderation records

Revision ID: 9c3e7a1b5d20
Revises: 6f2a8c9d1e43
Create Date: 2026-12-22
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "9c3e7a1b5d20"
down_revision: str | None = "6f2a8c9d1e43"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_moderations",
        sa.Column(
            "review_threshold",
            sa.Numeric(precision=5, scale=4),
            server_default="0.6000",
            nullable=False,
        ),
    )
    op.add_column(
        "ai_moderations",
        sa.Column(
            "block_threshold",
            sa.Numeric(precision=5, scale=4),
            server_default="0.9800",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_ai_moderations_threshold_range"),
        "ai_moderations",
        "review_threshold >= 0 AND review_threshold < block_threshold "
        "AND block_threshold <= 1",
    )
    op.alter_column("ai_moderations", "review_threshold", server_default=None)
    op.alter_column("ai_moderations", "block_threshold", server_default=None)


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_ai_moderations_threshold_range"),
        "ai_moderations",
        type_="check",
    )
    op.drop_column("ai_moderations", "block_threshold")
    op.drop_column("ai_moderations", "review_threshold")
