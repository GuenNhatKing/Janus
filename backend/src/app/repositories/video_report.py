from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import ReportStatus, VideoViolationType
from app.models.video import Video
from app.models.video_report import VideoReport
from app.repositories.base import BaseRepository, Page


@dataclass
class GroupedVideoReportsPage:
    items: list[tuple[Video, list[VideoReport]]]
    total: int
    page: int
    page_size: int
    total_pages: int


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

    async def get_open_by_video_id_for_update(
        self,
        video_id: UUID,
    ) -> list[VideoReport]:
        stmt = (
            select(VideoReport)
            .where(
                VideoReport.video_id == video_id,
                VideoReport.status == ReportStatus.OPEN,
            )
            .order_by(VideoReport.created_at.asc(), VideoReport.id.asc())
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_grouped_moderation_reports(
        self,
        page: int,
        page_size: int,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
    ) -> GroupedVideoReportsPage:
        report_conditions = [VideoReport.status == report_status]
        if violation_type is not None:
            report_conditions.append(VideoReport.violation_type == violation_type)

        total_stmt = (
            select(func.count(func.distinct(Video.id)))
            .select_from(Video)
            .join(VideoReport, VideoReport.video_id == Video.id)
            .where(Video.deleted_at.is_(None), *report_conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        video_ids_stmt = (
            select(Video.id)
            .join(VideoReport, VideoReport.video_id == Video.id)
            .where(Video.deleted_at.is_(None), *report_conditions)
            .group_by(Video.id)
            .order_by(func.max(VideoReport.created_at).desc(), Video.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        video_ids = list((await self.db.execute(video_ids_stmt)).scalars().all())
        if not video_ids:
            return GroupedVideoReportsPage(
                items=[],
                total=total,
                page=page,
                page_size=page_size,
                total_pages=total_pages,
            )

        videos_stmt = (
            select(Video)
            .options(
                selectinload(Video.owner),
                selectinload(Video.claimed_by),
            )
            .where(Video.id.in_(video_ids))
        )
        videos = list((await self.db.execute(videos_stmt)).scalars().all())
        videos_by_id = {video.id: video for video in videos}

        reports_stmt = (
            select(VideoReport)
            .options(selectinload(VideoReport.reporter))
            .where(VideoReport.video_id.in_(video_ids), *report_conditions)
            .order_by(VideoReport.created_at.desc(), VideoReport.id.desc())
        )
        reports = list((await self.db.execute(reports_stmt)).scalars().all())
        reports_by_video_id: dict[UUID, list[VideoReport]] = {
            vid: [] for vid in video_ids
        }
        for report in reports:
            reports_by_video_id.setdefault(report.video_id, []).append(report)

        items = [
            (videos_by_id[vid], reports_by_video_id.get(vid, []))
            for vid in video_ids
            if vid in videos_by_id
        ]
        return GroupedVideoReportsPage(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
