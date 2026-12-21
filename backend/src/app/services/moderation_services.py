from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import ModerationStatus, VideoStatus, VideoVisibility
from app.core.exceptions import (
    InvalidModerationReviewException,
    ModerationClaimConflictException,
    ModerationClaimNotFoundException,
    ModerationClaimPermissionException,
    ModerationVideoAlreadyReviewedException,
    VideoNotFoundException,
    VideoNotPendingReviewException,
)
from app.core.messages import ModerationMessage
from app.models.moderation_review import ModerationReview
from app.models.user import User
from app.models.video import Video
from app.repositories.base import Page
from app.repositories.moderation_review import ModerationReviewRepository
from app.repositories.video import VideoRepository
from app.schemas.moderation import ModerationReviewCreateRequest


class ModerationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.video_repo = VideoRepository(db)
        self.review_repo = ModerationReviewRepository(db)

    async def list_videos(
        self,
        page: int,
        page_size: int,
        search: str | None,
        is_claimed: bool | None,
        owner_id: UUID | None,
        visibility: VideoVisibility | None,
    ) -> Page[Video]:
        return await self.video_repo.get_moderation_queue(
            page=page,
            page_size=page_size,
            search=search,
            is_claimed=is_claimed,
            owner_id=owner_id,
            visibility=visibility,
        )

    async def get_video(self, video_id: UUID) -> Video:
        video = await self.video_repo.get_for_moderation(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        return video

    async def claim_video(self, video_id: UUID, moderator: User) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if await self.review_repo.exists([ModerationReview.video_id == video.id]):
            raise ModerationVideoAlreadyReviewedException()

        if video.claimed_by_id is not None:
            if video.claimed_by_id == moderator.id:
                return await self.get_video(video_id)
            raise ModerationClaimConflictException()

        try:
            video.claimed_by_id = moderator.id
            video.claimed_at = datetime.now(timezone.utc)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return await self.get_video(video_id)

    async def release_video(self, video_id: UUID, moderator: User) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if video.claimed_by_id is None:
            raise ModerationClaimNotFoundException()
        if video.claimed_by_id != moderator.id:
            raise ModerationClaimPermissionException()

        try:
            video.claimed_by_id = None
            video.claimed_at = None
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return await self.get_video(video_id)

    async def create_review(
        self,
        video_id: UUID,
        moderator: User,
        payload: ModerationReviewCreateRequest,
    ) -> ModerationReview:
        if (
            payload.status == ModerationStatus.REJECT
            and payload.reject_reason is None
        ):
            raise InvalidModerationReviewException(
                ModerationMessage.REJECT_REASON_REQUIRED.value
            )
        if (
            payload.status == ModerationStatus.APPROVE
            and payload.reject_reason is not None
        ):
            raise InvalidModerationReviewException(
                ModerationMessage.REJECT_REASON_NOT_ALLOWED.value
            )

        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if video.claimed_by_id is None:
            raise ModerationClaimNotFoundException()
        if video.claimed_by_id != moderator.id:
            raise ModerationClaimPermissionException()
        if await self.review_repo.exists([ModerationReview.video_id == video.id]):
            raise ModerationVideoAlreadyReviewedException()

        try:
            review = await self.review_repo.create(
                {
                    "video_id": video.id,
                    "moderator_id": moderator.id,
                    "status": payload.status,
                    "reject_reason": payload.reject_reason,
                }
            )
            review_id = review.id
            video.claimed_by_id = None
            video.claimed_at = None
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        result = await self.review_repo.get_with_moderator(review_id)
        if result is None:
            raise VideoNotFoundException()
        return result

    async def get_review_history(
        self,
        video_id: UUID,
        page: int,
        page_size: int,
    ) -> Page[ModerationReview]:
        await self.get_video(video_id)
        return await self.review_repo.get_video_reviews(
            video_id=video_id,
            page=page,
            page_size=page_size,
        )
