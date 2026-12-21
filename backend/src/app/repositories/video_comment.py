from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import ReportStatus, VideoViolationType
from app.models.user import User
from app.models.video import Video
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport
from app.repositories.base import BaseRepository, Page


class VideoCommentRepository(BaseRepository[VideoComment]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoComment)

    async def get_by_id_for_update(self, comment_id: UUID) -> VideoComment | None:
        stmt = select(VideoComment).where(
            VideoComment.id == comment_id
        ).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_replies_for_update(
        self,
        parent_id: UUID,
    ) -> list[VideoComment]:
        stmt = select(VideoComment).where(
            VideoComment.parent_id == parent_id,
            VideoComment.deleted_at.is_(None),
        ).with_for_update()
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_reported_comments(
        self,
        page: int,
        page_size: int,
        search: str | None,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
        video_id: UUID | None,
        author_id: UUID | None,
    ) -> Page[VideoComment]:
        report_conditions = [VideoCommentReport.status == report_status]
        if violation_type is not None:
            report_conditions.append(
                VideoCommentReport.violation_type == violation_type
            )

        conditions = [
            VideoComment.deleted_at.is_(None),
            VideoComment.reports.any(and_(*report_conditions)),
        ]

        if video_id is not None:
            conditions.append(VideoComment.video_id == video_id)

        if author_id is not None:
            conditions.append(VideoComment.author_id == author_id)

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    VideoComment.content.ilike(search_pattern),
                    VideoComment.author.has(
                        or_(
                            User.username.ilike(search_pattern),
                            User.display_name.ilike(search_pattern),
                        )
                    ),
                    VideoComment.video.has(Video.caption.ilike(search_pattern)),
                    VideoComment.reports.any(
                        or_(
                            VideoCommentReport.detail.ilike(search_pattern),
                            VideoCommentReport.reporter.has(
                                or_(
                                    User.email.ilike(search_pattern),
                                    User.username.ilike(search_pattern),
                                    User.display_name.ilike(search_pattern),
                                )
                            ),
                        )
                    ),
                )
            )

        total_stmt = (
            select(func.count(VideoComment.id))
            .where(*conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(VideoComment)
            .options(
                selectinload(VideoComment.author),
                selectinload(VideoComment.video),
                selectinload(VideoComment.reports).selectinload(
                    VideoCommentReport.reporter
                ),
            )
            .where(*conditions)
            .order_by(VideoComment.created_at.desc(), VideoComment.id.desc())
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
