from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import ReportStatus, VideoViolationType
from app.models.video import Video
from app.models.video_report import VideoReport
from app.repositories.base import BaseRepository, Page


class VideoReportRepository(BaseRepository[VideoReport]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoReport)

    async def get_by_video_and_reporter(
        self,
        video_id: UUID,
        reporter_id: UUID,
    ) -> VideoReport | None:
        stmt = select(VideoReport).where(
            VideoReport.video_id == video_id,
            VideoReport.reporter_id == reporter_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_for_update(self, report_id: UUID) -> VideoReport | None:
        stmt = (
            select(VideoReport)
            .where(VideoReport.id == report_id)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_for_moderation(self, report_id: UUID) -> VideoReport | None:
        stmt = (
            select(VideoReport)
            .options(
                selectinload(VideoReport.reporter),
                selectinload(VideoReport.video).selectinload(Video.owner),
            )
            .where(VideoReport.id == report_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_moderation_reports(
        self,
        page: int,
        page_size: int,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
        video_id: UUID | None,
        reporter_id: UUID | None,
    ) -> Page[VideoReport]:
        conditions = [VideoReport.status == report_status]

        if violation_type is not None:
            conditions.append(VideoReport.violation_type == violation_type)

        if video_id is not None:
            conditions.append(VideoReport.video_id == video_id)

        if reporter_id is not None:
            conditions.append(VideoReport.reporter_id == reporter_id)

        total_stmt = select(func.count(VideoReport.id)).where(*conditions)
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(VideoReport)
            .options(
                selectinload(VideoReport.reporter),
                selectinload(VideoReport.video).selectinload(Video.owner),
            )
            .where(*conditions)
            .order_by(VideoReport.created_at.desc(), VideoReport.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
