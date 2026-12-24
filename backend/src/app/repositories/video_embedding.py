from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_embedding import VideoEmbedding
from app.repositories.base import BaseRepository


class VideoEmbeddingRepository(BaseRepository[VideoEmbedding]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoEmbedding)

    async def upsert_many(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return

        stmt = insert(VideoEmbedding).values(records)
        stmt = stmt.on_conflict_do_update(
            index_elements=[VideoEmbedding.video_id],
            set_={
                "embedding": stmt.excluded.embedding,
                "model_name": stmt.excluded.model_name,
                "content_hash": stmt.excluded.content_hash,
                "updated_at": func.now(),
            },
        )
        await self.db.execute(stmt)

    async def delete_by_video_ids(self, video_ids: Sequence[UUID]) -> None:
        if video_ids:
            await self.db.execute(
                delete(VideoEmbedding).where(VideoEmbedding.video_id.in_(video_ids))
            )
