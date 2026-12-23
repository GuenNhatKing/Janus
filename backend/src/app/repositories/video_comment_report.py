from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ReportStatus
from app.models.video_comment_report import VideoCommentReport
from app.repositories.base import BaseRepository


class VideoCommentReportRepository(BaseRepository[VideoCommentReport]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoCommentReport)

    async def get_by_comment_and_reporter(
        self,
        comment_id: UUID,
        reporter_id: UUID,
    ) -> VideoCommentReport | None:
        stmt = select(VideoCommentReport).where(
            VideoCommentReport.comment_id == comment_id,
            VideoCommentReport.reporter_id == reporter_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_open_by_comment_id(
        self,
        comment_id: UUID,
    ) -> list[VideoCommentReport]:
        stmt = (
            select(VideoCommentReport)
            .where(
                VideoCommentReport.comment_id == comment_id,
                VideoCommentReport.status == ReportStatus.OPEN,
            )
            .order_by(VideoCommentReport.created_at, VideoCommentReport.id)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def resolve_open_reports(self, comment_ids: list[UUID]) -> None:
        if not comment_ids:
            return

        stmt = (
            update(VideoCommentReport)
            .where(
                VideoCommentReport.comment_id.in_(comment_ids),
                VideoCommentReport.status == ReportStatus.OPEN,
            )
            .values(status=ReportStatus.RESOLVED)
        )
        await self.db.execute(stmt)
