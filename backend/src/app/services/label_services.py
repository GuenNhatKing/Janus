from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoStatus, VideoVisibility
from app.core.exceptions import LabelNotFoundException
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.models.video_label import VideoLabel
from app.repositories.base import Page
from app.repositories.label import LabelRepository
from app.repositories.video import VideoRepository


class LabelService:
    def __init__(self, db: AsyncSession) -> None:
        self.label_repo = LabelRepository(db)
        self.video_repo = VideoRepository(db)

    async def list_labels(
        self,
        page: int,
        page_size: int,
        search: str | None,
    ) -> Page[Label]:
        conditions = []
        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Label.name.ilike(search_pattern),
                    Label.slug.ilike(search_pattern),
                    Label.description.ilike(search_pattern),
                )
            )

        return await self.label_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[Label.name.asc(), Label.id.asc()],
            conditions=conditions,
        )

    async def get_label_by_slug(self, slug: str) -> Label:
        label = await self.label_repo.get_by_field("slug", slug)
        if label is None:
            raise LabelNotFoundException()
        return label

    async def get_label_videos(
        self,
        slug: str,
        current_user: User | None,
        page: int,
        page_size: int,
    ) -> Page[Video]:
        label = await self.get_label_by_slug(slug)
        conditions = [
            Video.deleted_at.is_(None),
            Video.id.in_(
                select(VideoLabel.video_id).where(VideoLabel.label_id == label.id)
            ),
        ]

        public_video = and_(
            Video.visibility == VideoVisibility.PUBLIC,
            Video.status == VideoStatus.PUBLISHED,
        )
        if current_user is None:
            conditions.append(public_video)
        else:
            conditions.append(
                or_(
                    public_video,
                    Video.owner_id == current_user.id,
                )
            )

        return await self.video_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[Video.created_at.desc(), Video.id.desc()],
            conditions=conditions,
        )
