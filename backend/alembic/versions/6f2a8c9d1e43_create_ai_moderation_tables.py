"""create AI moderation tables with thresholds and processing statuses

Revision ID: 6f2a8c9d1e43
Revises: 71764b2438c5
Create Date: 2026-12-22
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "6f2a8c9d1e43"
down_revision: str | None = "71764b2438c5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_moderations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("video_id", sa.Uuid(), nullable=False),
        sa.Column(
            "category",
            sa.Enum(
                "NSFW",
                "VIOLENCE",
                name="ai_moderation_category",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "PENDING",
                "RUNNING",
                "ALLOW",
                "REVIEW",
                "BLOCK",
                "FAILED",
                name="ai_moderation_status",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("max_score", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("review_threshold", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("block_threshold", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("model_version", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "max_score IS NULL OR (max_score >= 0 AND max_score <= 1)",
            name=op.f("ck_ai_moderations_score_range"),
        ),
        sa.CheckConstraint(
            "review_threshold >= 0 AND review_threshold < block_threshold "
            "AND block_threshold <= 1",
            name=op.f("ck_ai_moderations_threshold_range"),
        ),
        sa.CheckConstraint(
            "(status IN ('PENDING', 'RUNNING', 'FAILED') AND max_score IS NULL) "
            "OR (status IN ('ALLOW', 'REVIEW', 'BLOCK') AND max_score IS NOT NULL)",
            name=op.f("ck_ai_moderations_status_score_consistency"),
        ),
        sa.ForeignKeyConstraint(
            ["video_id"],
            ["videos.id"],
            name=op.f("fk_ai_moderations_video_id_videos"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_moderations")),
        sa.UniqueConstraint(
            "video_id",
            "category",
            "model_version",
            name="uq_ai_moderations_video_category_model_version",
        ),
    )
    op.create_index(
        "ix_ai_moderations_video_category_created_at",
        "ai_moderations",
        ["video_id", "category", "created_at"],
        unique=False,
    )
    op.create_table(
        "ai_moderation_evidences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("ai_moderation_id", sa.Uuid(), nullable=False),
        sa.Column("start_time_ms", sa.BigInteger(), nullable=False),
        sa.Column("end_time_ms", sa.BigInteger(), nullable=False),
        sa.Column("max_score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.CheckConstraint(
            "start_time_ms >= 0",
            name=op.f("ck_ai_moderation_evidences_start_time_non_negative"),
        ),
        sa.CheckConstraint(
            "end_time_ms >= start_time_ms",
            name=op.f("ck_ai_moderation_evidences_valid_time_range"),
        ),
        sa.CheckConstraint(
            "max_score >= 0 AND max_score <= 1",
            name=op.f("ck_ai_moderation_evidences_score_range"),
        ),
        sa.ForeignKeyConstraint(
            ["ai_moderation_id"],
            ["ai_moderations.id"],
            name=op.f("fk_ai_moderation_evidences_ai_moderation_id_ai_moderations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_moderation_evidences")),
    )
    op.create_index(
        "ix_ai_moderation_evidences_moderation_start_time",
        "ai_moderation_evidences",
        ["ai_moderation_id", "start_time_ms"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ai_moderation_evidences_moderation_start_time",
        table_name="ai_moderation_evidences",
    )
    op.drop_table("ai_moderation_evidences")
    op.drop_index(
        "ix_ai_moderations_video_category_created_at",
        table_name="ai_moderations",
    )
    op.drop_table("ai_moderations")
