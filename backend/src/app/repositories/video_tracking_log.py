from uuid import UUID, uuid4

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_tracking_log import VideoTrackingLog
from app.repositories.base import BaseRepository


class VideoTrackingLogRepository(BaseRepository[VideoTrackingLog]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoTrackingLog)

    async def insert_many_ignore_duplicates(
        self,
        events: list[dict[str, object]],
    ) -> list[UUID]:
        if not events:
            return []

        insert_statement = (
            sqlite_insert
            if self.db.get_bind().dialect.name == "sqlite"
            else postgresql_insert
        )
        statement = (
            insert_statement(VideoTrackingLog)
            .values([{**event, "id": uuid4()} for event in events])
            .on_conflict_do_nothing(index_elements=[VideoTrackingLog.event_id])
            .returning(VideoTrackingLog.event_id)
        )
        result = await self.db.execute(statement)
        return list(result.scalars().all())
