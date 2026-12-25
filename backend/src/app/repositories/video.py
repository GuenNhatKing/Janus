from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import VideoStatus, VideoVisibility
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.models.video_embedding import VideoEmbedding
from app.models.video_label import VideoLabel
from app.repositories.base import BaseRepository, Page


class VideoRepository(BaseRepository[Video]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Video)

    async def get_by_id_for_update(self, video_id: UUID) -> Video | None:
        stmt = select(Video).where(Video.id == video_id).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_failed_by_ids_for_update(
        self,
        video_ids: Sequence[UUID],
    ) -> list[Video]:
        if not video_ids:
            return []

        stmt = (
            select(Video)
            .where(
                Video.id.in_(video_ids),
                Video.deleted_at.is_(None),
                Video.status == VideoStatus.FAILED,
            )
            .order_by(Video.id.asc())
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_for_moderation(self, video_id: UUID) -> Video | None:
        stmt = (
            select(Video)
            .options(
                selectinload(Video.owner),
                selectinload(Video.claimed_by),
            )
            .where(Video.id == video_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_feed_rows(
        self,
        video_ids: list[UUID],
    ) -> list[tuple[Video, User, Label | None]]:
        stmt = (
            select(Video, User, Label)
            .join(User, User.id == Video.owner_id)
            .outerjoin(VideoLabel, VideoLabel.video_id == Video.id)
            .outerjoin(Label, Label.id == VideoLabel.label_id)
            .where(
                Video.id.in_(video_ids),
                Video.deleted_at.is_(None),
                Video.visibility == VideoVisibility.PUBLIC,
                Video.status == VideoStatus.PUBLISHED,
                Video.hls_master_path.is_not(None),
            )
            .order_by(Video.id, Label.name)
        )
        result = await self.db.execute(stmt)
        return list(result.all())

    async def get_latest_published_for_feed_index(
        self,
        limit: int,
    ) -> list[tuple[Video, list[Label]]]:
        video_ids_stmt = (
            select(Video.id)
            .where(
                Video.deleted_at.is_(None),
                Video.visibility == VideoVisibility.PUBLIC,
                Video.status == VideoStatus.PUBLISHED,
                Video.hls_master_path.is_not(None),
            )
            .order_by(
                Video.published_at.desc().nulls_last(),
                Video.created_at.desc(),
                Video.id.desc(),
            )
            .limit(limit)
        )
        video_ids = list((await self.db.execute(video_ids_stmt)).scalars().all())
        if not video_ids:
            return []

        rows_stmt = (
            select(Video, Label)
            .outerjoin(VideoLabel, VideoLabel.video_id == Video.id)
            .outerjoin(Label, Label.id == VideoLabel.label_id)
            .where(Video.id.in_(video_ids))
            .order_by(Label.name)
        )
        grouped: dict[UUID, tuple[Video, list[Label]]] = {}
        for video, label in (await self.db.execute(rows_stmt)).all():
            item = grouped.get(video.id)
            if item is None:
                grouped[video.id] = (video, [label] if label is not None else [])
            elif label is not None:
                item[1].append(label)

        return [grouped[video_id] for video_id in video_ids if video_id in grouped]

    async def get_embedding_source(
        self,
        video_id: UUID,
    ) -> tuple[Video, list[str], str | None, str | None] | None:
        stmt = (
            select(
                Video,
                Label.name,
                VideoEmbedding.content_hash,
                VideoEmbedding.model_name,
            )
            .outerjoin(VideoLabel, VideoLabel.video_id == Video.id)
            .outerjoin(Label, Label.id == VideoLabel.label_id)
            .outerjoin(VideoEmbedding, VideoEmbedding.video_id == Video.id)
            .where(Video.id == video_id)
            .order_by(Label.name)
        )
        rows = list((await self.db.execute(stmt)).all())
        if not rows:
            return None

        video, _, current_hash, current_model = rows[0]
        labels = [label_name for _, label_name, _, _ in rows if label_name is not None]
        return video, labels, current_hash, current_model

    async def get_with_hybrid_search(
        self,
        page: int,
        page_size: int,
        conditions: Sequence[ColumnElement[bool]],
        search_pattern: str,
        query_embedding: list[float],
        max_cosine_distance: float | None = None,
    ) -> Page[Video]:
        keyword_match = or_(
            Video.caption.ilike(search_pattern),
            Video.description.ilike(search_pattern),
        )
        distance = VideoEmbedding.embedding.cosine_distance(query_embedding)
        semantic_match: ColumnElement[bool] = VideoEmbedding.video_id.is_not(None)
        if max_cosine_distance is not None:
            semantic_match = and_(semantic_match, distance <= max_cosine_distance)
        candidates = or_(keyword_match, semantic_match)
        total_stmt = (
            select(func.count(Video.id))
            .select_from(Video)
            .outerjoin(VideoEmbedding, VideoEmbedding.video_id == Video.id)
            .where(*conditions, candidates)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        items_stmt = (
            select(Video)
            .outerjoin(VideoEmbedding, VideoEmbedding.video_id == Video.id)
            .where(*conditions, candidates)
            .order_by(
                case((keyword_match, 0), else_=1).asc(),
                case((VideoEmbedding.video_id.is_(None), 1), else_=0).asc(),
                distance.asc().nulls_last(),
                Video.created_at.desc(),
                Video.id.desc(),
            )
            .offset((page - 1) * page_size)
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

    async def get_moderation_queue(
        self,
        page: int,
        page_size: int,
        search: str | None,
        is_claimed: bool | None,
        owner_id: UUID | None,
        visibility: VideoVisibility | None,
    ) -> Page[Video]:
        conditions = [
            Video.deleted_at.is_(None),
            Video.status == VideoStatus.PENDING_REVIEW,
            ~Video.moderation_reviews.any(),
        ]

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Video.caption.ilike(search_pattern),
                    Video.description.ilike(search_pattern),
                    Video.owner.has(
                        or_(
                            User.email.ilike(search_pattern),
                            User.username.ilike(search_pattern),
                            User.display_name.ilike(search_pattern),
                        )
                    ),
                )
            )

        if is_claimed is not None:
            conditions.append(
                Video.claimed_by_id.is_not(None)
                if is_claimed
                else Video.claimed_by_id.is_(None)
            )

        if owner_id is not None:
            conditions.append(Video.owner_id == owner_id)

        if visibility is not None:
            conditions.append(Video.visibility == visibility)

        total_stmt = (
            select(func.count())
            .select_from(Video)
            .where(*conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(Video)
            .options(
                selectinload(Video.owner),
                selectinload(Video.claimed_by),
            )
            .where(*conditions)
            .order_by(Video.created_at.asc(), Video.id.asc())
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
