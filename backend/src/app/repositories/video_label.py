from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_label import VideoLabel
from app.repositories.base import BaseRepository


class VideoLabelRepository(BaseRepository[VideoLabel]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoLabel)

    async def delete_by_video_id(self, video_id: UUID) -> None:
        stmt = delete(VideoLabel).where(VideoLabel.video_id == video_id)
        await self.db.execute(stmt)

    async def delete_by_label_id(self, label_id: UUID) -> None:
        stmt = delete(VideoLabel).where(VideoLabel.label_id == label_id)
        await self.db.execute(stmt)

    async def create_many(
        self,
        video_id: UUID,
        label_ids: list[UUID],
    ) -> list[VideoLabel]:
        video_labels = [
            VideoLabel(video_id=video_id, label_id=label_id)
            for label_id in label_ids
        ]
        if video_labels:
            self.db.add_all(video_labels)
            await self.db.flush()

        return video_labels
