from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import (
    BLOCK_THRESHOLD,
    MODEL_VERSION,
    NSFW_JOB_ERROR_MESSAGE_MAX_LENGTH,
    NSFW_MODERATION_TASK,
    REVIEW_THRESHOLD,
)
from app.ai.nsfw.utils.evidence import to_score_decimal
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    OutboxEventStatus,
    VideoStatus,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.outbox_event import OutboxEvent
from app.models.video import Video
from app.models.video_job import VideoJob
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository

if TYPE_CHECKING:
    from app.ai.nsfw.main import NSFWVideoModerator
    from app.ai.nsfw.schemas import NSFWModerationResult


class AIModerationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.moderation_repo = AIModerationRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.video_repo = VideoRepository(db)
        self.video_job_repo = VideoJobRepository(db)

    async def schedule_nsfw_moderation(self, video_id: UUID) -> AIModeration:
        try:
            video = await self.video_repo.get_by_id_for_update(video_id)
            if video is None or video.deleted_at is not None:
                raise VideoProcessingError(AIModerationMessage.VIDEO_NOT_FOUND.value)
            if video.status != VideoStatus.AI_MODERATING:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_JOB_INVALID.value
                )

            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                MODEL_VERSION,
                for_update=True,
            )
            if moderation is not None:
                if moderation.status == AIModerationStatus.FAILED:
                    video.status = VideoStatus.FAILED
                elif moderation.status in {
                    AIModerationStatus.ALLOW,
                    AIModerationStatus.REVIEW,
                    AIModerationStatus.BLOCK,
                }:
                    self._complete_video_from_result(video, moderation.status)
                await self.db.commit()
                return moderation

            moderation = AIModeration(
                video_id=video_id,
                category=AIModerationCategory.NSFW,
                status=AIModerationStatus.PENDING,
                max_score=None,
                review_threshold=to_score_decimal(REVIEW_THRESHOLD),
                block_threshold=to_score_decimal(BLOCK_THRESHOLD),
                model_version=MODEL_VERSION,
            )
            self.db.add(moderation)
            await self.db.flush()

            video_job = await self.video_job_repo.create(
                {
                    "video_id": video_id,
                    "job_name": JobName.NSFW_MODERATING,
                    "status": JobStatus.PENDING,
                }
            )
            await self.outbox_repo.create(
                {
                    "task_name": NSFW_MODERATION_TASK,
                    "payload": {
                        "video_id": str(video_id),
                        "video_job_id": str(video_job.id),
                    },
                    "status": OutboxEventStatus.PENDING,
                }
            )
            await self.db.commit()
            return moderation
        except Exception:
            await self.db.rollback()
            raise

    async def process_nsfw_moderation(
        self,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        video_path: str,
        moderator: NSFWVideoModerator,
    ) -> None:
        try:
            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                moderator.model_version,
                for_update=True,
            )
            video = await self.video_repo.get_by_id_for_update(video_id)
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)

            if moderation is None or video is None or job is None or event is None:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_COMPLETION_DATA_NOT_FOUND.value
                )
            if (
                video.deleted_at is not None
                or video.status != VideoStatus.AI_MODERATING
                or job.video_id != video_id
                or job.job_name != JobName.NSFW_MODERATING
                or event.task_name != NSFW_MODERATION_TASK
            ):
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_JOB_INVALID.value
                )

            if moderation.status in {
                AIModerationStatus.ALLOW,
                AIModerationStatus.REVIEW,
                AIModerationStatus.BLOCK,
            }:
                self._complete_video_from_result(video, moderation.status)
                self._complete_job(job, event)
                await self.db.commit()
                return

            moderation.status = AIModerationStatus.RUNNING
            job.status = JobStatus.RUNNING
            job.retry_count += 1
            job.started_at = datetime.now(timezone.utc)
            job.completed_at = None
            job.error_message = None
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        result = await asyncio.to_thread(
            moderator.moderate,
            video_id,
            video_path,
        )

        try:
            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                moderator.model_version,
                for_update=True,
            )
            video = await self.video_repo.get_by_id_for_update(video_id)
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)

            if moderation is None or video is None or job is None or event is None:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_COMPLETION_DATA_NOT_FOUND.value
                )
            if (
                video.deleted_at is not None
                or video.status != VideoStatus.AI_MODERATING
            ):
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_JOB_INVALID.value
                )

            await self._save_result(moderation, result)
            self._complete_video_from_result(video, result.status)
            self._complete_job(job, event)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def mark_nsfw_moderation_failed(
        self,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        error_message: str,
        model_version: str = MODEL_VERSION,
    ) -> None:
        try:
            moderation = await self.moderation_repo.get_by_video_category_version(
                video_id,
                AIModerationCategory.NSFW,
                model_version,
                for_update=True,
            )
            video = await self.video_repo.get_by_id_for_update(video_id)
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)

            if moderation is not None and moderation.status in {
                AIModerationStatus.ALLOW,
                AIModerationStatus.REVIEW,
                AIModerationStatus.BLOCK,
            }:
                if video is not None and video.status == VideoStatus.AI_MODERATING:
                    self._complete_video_from_result(video, moderation.status)
                self._complete_job(job, event)
            else:
                if moderation is not None:
                    moderation.status = AIModerationStatus.FAILED
                if video is not None and video.status == VideoStatus.AI_MODERATING:
                    video.status = VideoStatus.FAILED
                if job is not None:
                    job.status = JobStatus.FAILED
                    job.error_message = error_message[
                        :NSFW_JOB_ERROR_MESSAGE_MAX_LENGTH
                    ]
                    job.completed_at = datetime.now(timezone.utc)
                if event is not None:
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None

            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def _save_result(
        self,
        moderation: AIModeration,
        result: NSFWModerationResult,
    ) -> None:
        await self.db.execute(
            delete(AIModerationEvidence).where(
                AIModerationEvidence.ai_moderation_id == moderation.id,
            )
        )

        moderation.status = result.status
        moderation.max_score = result.max_score
        moderation.review_threshold = result.review_threshold
        moderation.block_threshold = result.block_threshold

        self.db.add_all(
            [
                AIModerationEvidence(
                    ai_moderation_id=moderation.id,
                    start_time_ms=evidence.start_time_ms,
                    end_time_ms=evidence.end_time_ms,
                    max_score=evidence.max_score,
                )
                for evidence in result.evidences
            ]
        )

    @staticmethod
    def _complete_video_from_result(
        video: Video,
        moderation_status: AIModerationStatus,
    ) -> None:
        if moderation_status == AIModerationStatus.BLOCK:
            video.status = VideoStatus.REJECTED
        elif moderation_status == AIModerationStatus.REVIEW:
            video.status = VideoStatus.PENDING_REVIEW
        elif moderation_status == AIModerationStatus.ALLOW:
            video.status = VideoStatus.PUBLISHED
            if video.published_at is None:
                video.published_at = datetime.now(timezone.utc)

    @staticmethod
    def _complete_job(
        job: VideoJob | None,
        event: OutboxEvent | None,
    ) -> None:
        if job is not None:
            job.status = JobStatus.SUCCEEDED
            job.error_message = None
            job.completed_at = datetime.now(timezone.utc)
        if event is not None:
            event.status = OutboxEventStatus.COMPLETED
            event.payload = None
