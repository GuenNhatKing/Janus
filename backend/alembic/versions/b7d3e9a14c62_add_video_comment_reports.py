"""add video comment reports

Revision ID: b7d3e9a14c62
Revises: a82d6f7c91b4
Create Date: 2026-12-21 08:11:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d3e9a14c62"
down_revision: str | Sequence[str] | None = "a82d6f7c91b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "video_comment_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("comment_id", sa.Uuid(), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=True),
        sa.Column("violation_type", sa.String(length=32), nullable=False),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["comment_id"],
            ["video_comments.id"],
            name=op.f("fk_video_comment_reports_comment_id_video_comments"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reporter_id"],
            ["users.id"],
            name=op.f("fk_video_comment_reports_reporter_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_video_comment_reports")),
        sa.UniqueConstraint(
            "comment_id",
            "reporter_id",
            name="uq_video_comment_report_comment_reporter",
        ),
    )
    op.create_index(
        op.f("ix_video_comment_reports_comment_id"),
        "video_comment_reports",
        ["comment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_video_comment_reports_reporter_id"),
        "video_comment_reports",
        ["reporter_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_video_comment_reports_violation_type"),
        "video_comment_reports",
        ["violation_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_video_comment_reports_status"),
        "video_comment_reports",
        ["status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_video_comment_reports_status"),
        table_name="video_comment_reports",
    )
    op.drop_index(
        op.f("ix_video_comment_reports_violation_type"),
        table_name="video_comment_reports",
    )
    op.drop_index(
        op.f("ix_video_comment_reports_reporter_id"),
        table_name="video_comment_reports",
    )
    op.drop_index(
        op.f("ix_video_comment_reports_comment_id"),
        table_name="video_comment_reports",
    )
    op.drop_table("video_comment_reports")
