"""add ocr moderation enums

Revision ID: d4e5f6a7b8c0
Revises: c3d4e5f6a7b9
Create Date: 2026-12-27

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c0"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "ai_moderations",
        "category",
        existing_type=sa.Enum(
            "NSFW",
            "VIOLENCE",
            "AUDIO",
            name="ai_moderation_category",
            native_enum=False,
        ),
        type_=sa.Enum(
            "NSFW",
            "VIOLENCE",
            "AUDIO",
            "OCR",
            name="ai_moderation_category",
            native_enum=False,
        ),
        existing_nullable=False,
    )
    op.alter_column(
        "video_jobs",
        "job_name",
        existing_type=sa.Enum(
            "UPLOADING",
            "TRANSCODING",
            "NSFW_MODERATING",
            "VIOLENCE_MODERATING",
            "AUDIO_MODERATING",
            name="job_name",
            native_enum=False,
        ),
        type_=sa.Enum(
            "UPLOADING",
            "TRANSCODING",
            "NSFW_MODERATING",
            "VIOLENCE_MODERATING",
            "AUDIO_MODERATING",
            "OCR_MODERATING",
            name="job_name",
            native_enum=False,
        ),
        existing_nullable=False,
    )
    op.alter_column(
        "worker_nodes",
        "worker_type",
        existing_type=sa.Enum(
            "DISPATCHER",
            "VIDEO_TRANSCODER",
            "NSFW_MODERATOR",
            "VIOLENCE_MODERATOR",
            "AUDIO_MODERATOR",
            "VIDEO_EMBEDDING",
            "WEB_WORKER",
            "EMAIL_WORKER",
            name="worker_type",
            native_enum=False,
        ),
        type_=sa.Enum(
            "DISPATCHER",
            "VIDEO_TRANSCODER",
            "NSFW_MODERATOR",
            "VIOLENCE_MODERATOR",
            "AUDIO_MODERATOR",
            "OCR_MODERATOR",
            "VIDEO_EMBEDDING",
            "WEB_WORKER",
            "EMAIL_WORKER",
            name="worker_type",
            native_enum=False,
        ),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "worker_nodes",
        "worker_type",
        existing_type=sa.Enum(
            "DISPATCHER",
            "VIDEO_TRANSCODER",
            "NSFW_MODERATOR",
            "VIOLENCE_MODERATOR",
            "AUDIO_MODERATOR",
            "OCR_MODERATOR",
            "VIDEO_EMBEDDING",
            "WEB_WORKER",
            "EMAIL_WORKER",
            name="worker_type",
            native_enum=False,
        ),
        type_=sa.Enum(
            "DISPATCHER",
            "VIDEO_TRANSCODER",
            "NSFW_MODERATOR",
            "VIOLENCE_MODERATOR",
            "AUDIO_MODERATOR",
            "VIDEO_EMBEDDING",
            "WEB_WORKER",
            "EMAIL_WORKER",
            name="worker_type",
            native_enum=False,
        ),
        existing_nullable=False,
    )
    op.alter_column(
        "video_jobs",
        "job_name",
        existing_type=sa.Enum(
            "UPLOADING",
            "TRANSCODING",
            "NSFW_MODERATING",
            "VIOLENCE_MODERATING",
            "AUDIO_MODERATING",
            "OCR_MODERATING",
            name="job_name",
            native_enum=False,
        ),
        type_=sa.Enum(
            "UPLOADING",
            "TRANSCODING",
            "NSFW_MODERATING",
            "VIOLENCE_MODERATING",
            "AUDIO_MODERATING",
            name="job_name",
            native_enum=False,
        ),
        existing_nullable=False,
    )
    op.alter_column(
        "ai_moderations",
        "category",
        existing_type=sa.Enum(
            "NSFW",
            "VIOLENCE",
            "AUDIO",
            "OCR",
            name="ai_moderation_category",
            native_enum=False,
        ),
        type_=sa.Enum(
            "NSFW",
            "VIOLENCE",
            "AUDIO",
            name="ai_moderation_category",
            native_enum=False,
        ),
        existing_nullable=False,
    )
