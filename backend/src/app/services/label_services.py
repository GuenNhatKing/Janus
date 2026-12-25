from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import VIDEO_EMBEDDING_SYNC_TASK
from app.core.enums import (
    AuditAction,
    AuditTargetType,
    OutboxEventStatus,
    VideoStatus,
    VideoVisibility,
)
from app.core.exceptions import LabelAlreadyExistsException, LabelNotFoundException
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.models.video_label import VideoLabel
from app.repositories.audit_log import AuditLogRepository
from app.repositories.base import Page
from app.repositories.label import LabelRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_label import VideoLabelRepository
from app.schemas.label import LabelCreateRequest, LabelUpdateRequest
from app.services.redis_services import RedisService
from app.services.video_tracking_services import VideoFeedIndexService


class LabelService:
    def __init__(
        self,
        db: AsyncSession,
        redis_service: RedisService | None = None,
    ) -> None:
        self.db = db
        self.feed_index_service = (
            VideoFeedIndexService(redis_service) if redis_service is not None else None
        )
        self.label_repo = LabelRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.video_repo = VideoRepository(db)
        self.video_label_repo = VideoLabelRepository(db)
        self.audit_repo = AuditLogRepository(db)

    async def create_label(self, payload: LabelCreateRequest, actor: User) -> Label:
        if await self.label_repo.exists([Label.name == payload.name]) or await (
            self.label_repo.exists([Label.slug == payload.slug])
        ):
            raise LabelAlreadyExistsException()

        try:
            label = await self.label_repo.create(
                {
                    "name": payload.name,
                    "slug": payload.slug,
                    "description": payload.description,
                }
            )
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.LABEL_CREATED,
                    "target_type": AuditTargetType.LABEL,
                    "target_id": label.id,
                    "details": {
                        "name": label.name,
                        "slug": label.slug,
                    },
                }
            )
            await self.db.commit()
            await self.db.refresh(label)
            return label
        except IntegrityError:
            await self.db.rollback()
            if await self.label_repo.exists(
                [Label.name == payload.name]
            ) or await self.label_repo.exists([Label.slug == payload.slug]):
                raise LabelAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def update_label(
        self,
        label_id: UUID,
        payload: LabelUpdateRequest,
        actor: User,
    ) -> Label:
        label = await self.label_repo.get_by_id(label_id)
        if label is None:
            raise LabelNotFoundException()

        update_data = payload.model_dump(exclude_unset=True)
        if not update_data:
            return label

        changes = {
            key: {
                "before": getattr(label, key),
                "after": value,
            }
            for key, value in update_data.items()
        }
        name = update_data.get("name", label.name)
        slug = update_data.get("slug", label.slug)
        if await self.label_repo.exists(
            [Label.name == name, Label.id != label.id]
        ) or await self.label_repo.exists(
            [Label.slug == slug, Label.id != label.id]
        ):
            raise LabelAlreadyExistsException()

        try:
            name_changed = "name" in update_data and update_data["name"] != label.name
            await self.label_repo.update(label, update_data)
            if name_changed:
                video_ids = (
                    await self.video_label_repo.get_published_video_ids_by_label_id(
                        label.id
                    )
                )
                await self.outbox_repo.create_many(
                    [
                        {
                            "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                            "payload": {"video_id": str(video_id)},
                            "status": OutboxEventStatus.PENDING,
                        }
                        for video_id in video_ids
                    ]
                )
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.LABEL_UPDATED,
                    "target_type": AuditTargetType.LABEL,
                    "target_id": label.id,
                    "details": {"changes": changes},
                }
            )
            await self.db.commit()
            await self.db.refresh(label)
            return label
        except IntegrityError:
            await self.db.rollback()
            if await self.label_repo.exists(
                [Label.name == name, Label.id != label.id]
            ) or await self.label_repo.exists(
                [Label.slug == slug, Label.id != label.id]
            ):
                raise LabelAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def delete_label(self, label_id: UUID, actor: User) -> None:
        label = await self.label_repo.get_by_id(label_id)
        if label is None:
            raise LabelNotFoundException()

        try:
            affected_video_ids = (
                await self.video_label_repo.get_published_video_ids_by_label_id(
                    label.id
                )
            )
            await self.video_label_repo.delete_by_label_id(label.id)
            await self.label_repo.delete(label)
            await self.outbox_repo.create_many(
                [
                    {
                        "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                        "payload": {"video_id": str(video_id)},
                        "status": OutboxEventStatus.PENDING,
                    }
                    for video_id in affected_video_ids
                ]
            )
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.LABEL_DELETED,
                    "target_type": AuditTargetType.LABEL,
                    "target_id": label.id,
                    "details": {
                        "name": label.name,
                        "slug": label.slug,
                    },
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if self.feed_index_service is not None:
            await self.feed_index_service.remove_label(label_id)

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
