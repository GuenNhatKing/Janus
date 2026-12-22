from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import BLOCK_THRESHOLD, MODEL_VERSION, REVIEW_THRESHOLD
from app.ai.nsfw.main import NSFWVideoModerator
from app.ai.nsfw.schemas import NSFWModerationResult
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    VideoStatus,
)
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository


class AIModerationService:
    def __init__(
        self,
        db: AsyncSession,
        moderator: NSFWVideoModerator,
    ) -> None:
        self.db = db
        self.moderator = moderator
        self.moderation_repo = AIModerationRepository(db)
        self.video_repo = VideoRepository(db)
        self.video_job_repo = VideoJobRepository(db)

    async def create_pending(
        self,
        video_id: UUID,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
    ) -> AIModeration:
        existing = await self.moderation_repo.get_by_video_category_version(
            video_id,
            AIModerationCategory.NSFW,
            model_version,
        )
        if existing is not None:
            return existing

        moderation = AIModeration(
            video_id=video_id,
            category=AIModerationCategory.NSFW,
            status=AIModerationStatus.PENDING,
            max_score=None,
            review_threshold=review_threshold,
            block_threshold=block_threshold,
            model_version=model_version,
        )
        self.db.add(moderation)
        await self.db.flush()
        return moderation

    async def process(
        self,
        video_id: UUID,
        video_path: str,
        video_job_id: UUID,
    ) -> None:
        async with self.db.begin_nested():
            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                self.moderator.model_version,
                for_update=True,
            )
            video = await self.video_repo.get_by_id_for_update(video_id)
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)

            if (
                moderation is None
                or video is None
                or job is None
                or video.deleted_at is not None
                or video.status != VideoStatus.AI_MODERATING
                or job.video_id != video_id
                or job.job_name != JobName.NSFW_MODERATING
                or job.status == JobStatus.SUCCEEDED
            ):
                return

            if moderation.status in {
                AIModerationStatus.ALLOW,
                AIModerationStatus.REVIEW,
                AIModerationStatus.BLOCK,
            }:
                result = NSFWModerationResult(
                    video_id=video_id,
                    category=moderation.category,
                    status=moderation.status,
                    max_score=moderation.max_score,
                    review_threshold=moderation.review_threshold,
                    block_threshold=moderation.block_threshold,
                    model_version=moderation.model_version,
                    evidences=(),
                )
            else:
                moderation.status = AIModerationStatus.RUNNING
                job.status = JobStatus.RUNNING
                job.retry_count += 1
                job.started_at = datetime.now(timezone.utc)
                job.completed_at = None
                await self.db.flush()
                result = None

        if result is None:
            result = await __import__("asyncio").to_thread(
                self.moderator.moderate,
                video_id,
                video_path,
            )

        async with self.db.begin_nested():
            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                self.moderator.model_version,
                for_update=True,
            )
            video = await self.video_repo.get_by_id_for_update(video_id)
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            if moderation is None or video is None or job is None:
                raise RuntimeError("Không tìm thấy dữ liệu hoàn tất NSFW Moderation")
            if video.deleted_at is not None or video.status != VideoStatus.AI_MODERATING:
                job.status = JobStatus.FAILED
                job.completed_at = datetime.now(timezone.utc)
                return

            if moderation.status not in {
                AIModerationStatus.ALLOW,
                AIModerationStatus.REVIEW,
                AIModerationStatus.BLOCK,
            }:
                moderation.status = result.status
                moderation.max_score = result.max_score
                moderation.review_threshold = result.review_threshold
                moderation.block_threshold = result.block_threshold
                moderation.evidences = [
                    AIModerationEvidence(
                        start_time_ms=evidence.start_time_ms,
                        end_time_ms=evidence.end_time_ms,
                        max_score=evidence.max_score,
                    )
                    for evidence in result.evidences
                ]

            if result.status == AIModerationStatus.BLOCK:
                video.status = VideoStatus.REJECTED
            elif result.status == AIModerationStatus.REVIEW:
                video.status = VideoStatus.PENDING_REVIEW
            else:
                video.status = VideoStatus.PUBLISHED
                video.published_at = datetime.now(timezone.utc)

            job.status = JobStatus.SUCCEEDED
            job.error_message = None
            job.completed_at = datetime.now(timezone.utc)
