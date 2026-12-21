"""add video transcoding workflow

Revision ID: e4b7c2d91a63
Revises: d8e3c6a91f42, f3fc626176c8
Create Date: 2026-12-21 19:00:00.000000
"""

from collections.abc import Sequence
from json import dumps
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "e4b7c2d91a63"
down_revision: str | Sequence[str] | None = ("d8e3c6a91f42", "f3fc626176c8")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE videos AS video
            SET status = CASE
                WHEN EXISTS (
                    SELECT 1 FROM video_jobs AS job
                    WHERE job.video_id = video.id
                      AND job.job_name = 'TRANSCODING'
                      AND job.status = 'SUCCEEDED'
                ) THEN 'AI_MODERATING'
                WHEN EXISTS (
                    SELECT 1 FROM video_jobs AS job
                    WHERE job.video_id = video.id
                      AND job.job_name IN ('UPLOADING', 'TRANSCODING')
                      AND job.status = 'FAILED'
                ) THEN 'FAILED'
                WHEN EXISTS (
                    SELECT 1 FROM video_jobs AS job
                    WHERE job.video_id = video.id
                      AND job.job_name = 'UPLOADING'
                      AND job.status = 'SUCCEEDED'
                ) THEN 'TRANSCODING'
                ELSE 'UPLOADING'
            END
            WHERE video.status = 'PROCESSING'
            """
        )
    )
    rows = bind.execute(
        sa.text(
            """
            SELECT video.id AS video_id, job.id AS video_job_id
            FROM videos AS video
            JOIN video_jobs AS job ON job.video_id = video.id
            WHERE video.status = 'TRANSCODING'
              AND job.job_name = 'TRANSCODING'
              AND job.status = 'PENDING'
              AND NOT EXISTS (
                  SELECT 1 FROM outbox_events AS event
                  WHERE event.task_name = 'process_video'
                    AND event.payload ->> 'video_job_id' = job.id::text
              )
            """
        )
    ).mappings()
    insert_event = sa.text(
        """
        INSERT INTO outbox_events (id, task_name, payload, status)
        VALUES (:id, 'process_video', CAST(:payload AS JSONB), 'PENDING')
        """
    )
    for row in rows:
        bind.execute(
            insert_event,
            {
                "id": uuid4(),
                "payload": dumps(
                    {
                        "video_id": str(row["video_id"]),
                        "video_job_id": str(row["video_job_id"]),
                    }
                ),
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM outbox_events WHERE task_name = 'process_video'")
    )
    bind.execute(
        sa.text(
            """
            UPDATE videos
            SET status = 'PROCESSING'
            WHERE status IN ('UPLOADING', 'TRANSCODING', 'AI_MODERATING')
            """
        )
    )
