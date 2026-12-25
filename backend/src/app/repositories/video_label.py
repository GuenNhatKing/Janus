from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoStatus
from app.models.label import Label
from app.models.video import Video
from app.models.video_label import VideoLabel
from app.repositories.base import BaseRepository


class VideoLabelRepository(BaseRepository[VideoLabel]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoLabel)

    async def get_labels_by_video_id(self, video_id: UUID) -> list[Label]:
        stmt = (
            select(Label)
            .join(VideoLabel, VideoLabel.label_id == Label.id)
            .where(VideoLabel.video_id == video_id)
            .order_by(Label.name, Label.id)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_published_video_ids_by_label_id(
        self,
        label_id: UUID,
    ) -> list[UUID]:
        stmt = (
            select(VideoLabel.video_id)
            .join(Video, Video.id == VideoLabel.video_id)
            .where(
                VideoLabel.label_id == label_id,
                Video.deleted_at.is_(None),
                Video.status == VideoStatus.PUBLISHED,
            )
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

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
