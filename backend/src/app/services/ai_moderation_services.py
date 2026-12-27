from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audio.constants import AUDIO_MODERATION_TASK
from app.ai.audio.constants import BLOCK_THRESHOLD as AUDIO_BLOCK_THRESHOLD
from app.ai.audio.constants import MODEL_VERSION as AUDIO_MODEL_VERSION
from app.ai.audio.constants import REVIEW_THRESHOLD as AUDIO_REVIEW_THRESHOLD
from app.ai.nsfw.constants import BLOCK_THRESHOLD as NSFW_BLOCK_THRESHOLD
from app.ai.nsfw.constants import MODEL_VERSION as NSFW_MODEL_VERSION
from app.ai.nsfw.constants import NSFW_MODERATION_TASK
from app.ai.nsfw.constants import REVIEW_THRESHOLD as NSFW_REVIEW_THRESHOLD
from app.ai.nsfw.utils.evidence import to_score_decimal
from app.ai.ocr.constants import BLOCK_THRESHOLD as OCR_BLOCK_THRESHOLD
from app.ai.ocr.constants import MODEL_VERSION as OCR_MODEL_VERSION
from app.ai.ocr.constants import OCR_MODERATION_TASK
from app.ai.ocr.constants import REVIEW_THRESHOLD as OCR_REVIEW_THRESHOLD
from app.ai.violence.constants import BLOCK_THRESHOLD as VIOLENCE_BLOCK_THRESHOLD
from app.ai.violence.constants import MODEL_VERSION as VIOLENCE_MODEL_VERSION
from app.ai.violence.constants import REVIEW_THRESHOLD as VIOLENCE_REVIEW_THRESHOLD
from app.ai.violence.constants import VIOLENCE_MODERATION_TASK
from app.core.constants import (
    VIDEO_EMBEDDING_SYNC_TASK,
    VIDEO_FEED_SYNC_TASK,
    VIDEO_JOB_ERROR_MESSAGE_MAX_LENGTH,
)
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    NotificationType,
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
from app.repositories.outbox_event import (
    TERMINAL_OUTBOX_STATUSES,
    OutboxEventRepository,
    abort_if_job_event_inactive,
)
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.services.notification_services import NotificationService

if TYPE_CHECKING:
    from app.ai.audio.main import AudioVideoModerator
    from app.ai.audio.schemas import AudioModerationResult
    from app.ai.nsfw.main import NSFWVideoModerator
    from app.ai.nsfw.schemas import NSFWModerationResult
    from app.ai.ocr.main import OCRVideoModerator
    from app.ai.ocr.schemas import OCRModerationResult
    from app.ai.violence.main import ViolenceVideoModerator
    from app.ai.violence.schemas import ViolenceModerationResult


SUCCESSFUL_MODERATION_STATUSES = {
    AIModerationStatus.ALLOW,
    AIModerationStatus.REVIEW,
    AIModerationStatus.BLOCK,
}
MODERATION_DEFINITIONS = (
    (
        AIModerationCategory.NSFW,
        NSFW_MODEL_VERSION,
        NSFW_REVIEW_THRESHOLD,
        NSFW_BLOCK_THRESHOLD,
        JobName.NSFW_MODERATING,
        NSFW_MODERATION_TASK,
    ),
    (
        AIModerationCategory.VIOLENCE,
        VIOLENCE_MODEL_VERSION,
        VIOLENCE_REVIEW_THRESHOLD,
        VIOLENCE_BLOCK_THRESHOLD,
        JobName.VIOLENCE_MODERATING,
        VIOLENCE_MODERATION_TASK,
    ),
    (
        AIModerationCategory.AUDIO,
        AUDIO_MODEL_VERSION,
        AUDIO_REVIEW_THRESHOLD,
        AUDIO_BLOCK_THRESHOLD,
        JobName.AUDIO_MODERATING,
        AUDIO_MODERATION_TASK,
    ),
    (
        AIModerationCategory.OCR,
        OCR_MODEL_VERSION,
        OCR_REVIEW_THRESHOLD,
        OCR_BLOCK_THRESHOLD,
        JobName.OCR_MODERATING,
        OCR_MODERATION_TASK,
    ),
)
AI_JOB_CONFIG: dict[JobName, tuple[AIModerationCategory, str, str]] = {
    job_name: (category, model_version, task_name)
    for category, model_version, _, _, job_name, task_name in MODERATION_DEFINITIONS
}


class AIModerationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.moderation_repo = AIModerationRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.video_repo = VideoRepository(db)
        self.video_job_repo = VideoJobRepository(db)
        self.notification_service = NotificationService(db)

    async def schedule_ai_moderations(
        self,
        video: Video,
        existing_moderations: list[AIModeration],
    ) -> None:
        if video.deleted_at is not None or video.status != VideoStatus.AI_MODERATING:
            raise VideoProcessingError(
                AIModerationMessage.MODERATION_JOB_INVALID.value
            )

        existing_keys = {
            (moderation.category, moderation.model_version)
            for moderation in existing_moderations
        }
        pending_definitions = [
            definition
            for definition in MODERATION_DEFINITIONS
            if (definition[0], definition[1]) not in existing_keys
        ]
        if not pending_definitions:
            return

        moderations: list[AIModeration] = []
        for category, model_version, review_threshold, block_threshold, _, _ in (
            pending_definitions
        ):
            moderations.append(
                AIModeration(
                    video_id=video.id,
                    category=category,
                    status=AIModerationStatus.PENDING,
                    max_score=None,
                    review_threshold=to_score_decimal(review_threshold),
                    block_threshold=to_score_decimal(block_threshold),
                    model_version=model_version,
                )
            )
        self.db.add_all(moderations)
        await self.db.flush()

        jobs = [
            VideoJob(
                video_id=video.id,
                job_name=definition[4],
                status=JobStatus.PENDING,
            )
            for definition in pending_definitions
        ]
        self.db.add_all(jobs)
        await self.db.flush()

        events = [
            OutboxEvent(
                task_name=definition[5],
                payload={
                    "video_id": str(video.id),
                    "video_job_id": str(job.id),
                },
                status=OutboxEventStatus.PENDING,
            )
            for definition, job in zip(
                pending_definitions,
                jobs,
                strict=True,
            )
        ]
        self.db.add_all(events)
        await self.db.flush()

        for job, event in zip(jobs, events, strict=True):
            job.active_outbox_event_id = event.id
        await self.db.flush()

    async def check_ai_moderations(self, video_id: UUID) -> None:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            return
        if video.status != VideoStatus.AI_MODERATING:
            return

        moderations = await self.moderation_repo.get_by_video_for_update(video_id)
        expected_moderations = [
            self._find_moderation(moderations, category, model_version)
            for category, model_version, *_ in MODERATION_DEFINITIONS
        ]

        if any(
            moderation is not None
            and moderation.status == AIModerationStatus.FAILED
            for moderation in expected_moderations
        ):
            video.status = VideoStatus.FAILED
            await self.notification_service.create_video_status_notification(
                recipient_id=video.owner_id,
                video_id=video.id,
                notification_type=NotificationType.VIDEO_FAILED,
                video_caption=video.caption,
                via_outbox=True,
            )
            return

        if any(
            moderation is None
            or moderation.status not in SUCCESSFUL_MODERATION_STATUSES
            for moderation in expected_moderations
        ):
            return

        statuses = {
            moderation.status
            for moderation in expected_moderations
            if moderation is not None
        }
        if AIModerationStatus.BLOCK in statuses:
            video.status = VideoStatus.REJECTED
            await self.notification_service.create_video_status_notification(
                recipient_id=video.owner_id,
                video_id=video.id,
                notification_type=NotificationType.VIDEO_REJECTED,
                video_caption=video.caption,
                via_outbox=True,
            )
        elif AIModerationStatus.REVIEW in statuses:
            video.status = VideoStatus.PENDING_REVIEW
            await self.notification_service.create_video_status_notification(
                recipient_id=video.owner_id,
                video_id=video.id,
                notification_type=NotificationType.VIDEO_PENDING_REVIEW,
                video_caption=video.caption,
                via_outbox=True,
            )
        else:
            video.status = VideoStatus.PUBLISHED
            if video.published_at is None:
                video.published_at = datetime.now(timezone.utc)
            await self.notification_service.create_video_status_notification(
                recipient_id=video.owner_id,
                video_id=video.id,
                notification_type=NotificationType.VIDEO_PUBLISHED,
                video_caption=video.caption,
                via_outbox=True,
            )
            await self.outbox_repo.create_many(
                [
                    {
                        "task_name": VIDEO_FEED_SYNC_TASK,
                        "payload": {"video_id": str(video.id)},
                        "status": OutboxEventStatus.PENDING,
                    },
                    {
                        "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                        "payload": {"video_id": str(video.id)},
                        "status": OutboxEventStatus.PENDING,
                    },
                ]
            )

    # Lock order: Video -> AIModeration rows -> VideoJob -> OutboxEvent.
    async def resolve_moderation_storage_path(
        self,
        *,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        category: AIModerationCategory,
        model_version: str,
        job_name: JobName,
        task_name: str,
    ) -> str | None:
        video = await self.video_repo.get_by_id(video_id)
        job = await self.video_job_repo.get_by_id(video_job_id)
        event = await self.outbox_repo.get_by_id(outbox_event_id)

        if event is not None and event.status in TERMINAL_OUTBOX_STATUSES:
            return None
        if (
            job is not None
            and event is not None
            and job.active_outbox_event_id is not None
            and job.active_outbox_event_id != event.id
        ):
            await self.outbox_repo.expire_if_active(outbox_event_id)
            await self.db.commit()
            return None

        if (
            video is None
            or job is None
            or event is None
            or video.deleted_at is not None
            or job.video_id != video_id
            or job.job_name != job_name
            or event.task_name != task_name
        ):
            raise VideoProcessingError(
                AIModerationMessage.MODERATION_JOB_INVALID.value
            )

        if video.status == VideoStatus.FAILED:
            await self.mark_moderation_failed(
                video_id,
                video_job_id,
                outbox_event_id,
                category,
                model_version,
                job_name,
                task_name,
                AIModerationMessage.VIDEO_ALREADY_FAILED.value,
            )
            return None
        if video.status != VideoStatus.AI_MODERATING:
            raise ValueError(AIModerationMessage.MODERATION_JOB_INVALID.value)

        return video.storage_path

    async def process_moderation(
        self,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        video_path: str,
        category: AIModerationCategory,
        model_version: str,
        job_name: JobName,
        task_name: str,
        moderator: (
            NSFWVideoModerator
            | ViolenceVideoModerator
            | AudioVideoModerator
            | OCRVideoModerator
        ),
    ) -> None:
        try:
            video = await self.video_repo.get_by_id_for_update(video_id)
            moderations = await self.moderation_repo.get_by_video_for_update(video_id)
            moderation = self._find_moderation(
                moderations,
                category,
                model_version,
            )
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)

            if video is None or moderation is None or job is None or event is None:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_COMPLETION_DATA_NOT_FOUND.value
                )
            if (
                job.video_id != video_id
                or job.job_name != job_name
                or event.task_name != task_name
            ):
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_JOB_INVALID.value
                )
            should_abort, mutated = abort_if_job_event_inactive(job, event)
            if should_abort:
                if mutated:
                    await self.db.commit()
                return

            if moderation.status in SUCCESSFUL_MODERATION_STATUSES:
                self._complete_job(job, event)
                await self.check_ai_moderations(video_id)
                await self.db.commit()
                return

            if moderation.status == AIModerationStatus.FAILED:
                await self.check_ai_moderations(video_id)
                self._fail_job(
                    job,
                    event,
                    AIModerationMessage.MODERATION_JOB_INVALID.value,
                )
                await self.db.commit()
                return

            if video.deleted_at is not None:
                moderation.status = AIModerationStatus.FAILED
                self._fail_job(
                    job,
                    event,
                    AIModerationMessage.MODERATION_JOB_INVALID.value,
                )
                await self.db.commit()
                return

            if video.status == VideoStatus.FAILED:
                moderation.status = AIModerationStatus.FAILED
                await self.check_ai_moderations(video_id)
                self._fail_job(
                    job,
                    event,
                    AIModerationMessage.VIDEO_ALREADY_FAILED.value,
                )
                await self.db.commit()
                return

            if video.status != VideoStatus.AI_MODERATING:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_JOB_INVALID.value
                )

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
        if (
            result.video_id != video_id
            or result.category != category
            or result.model_version != model_version
        ):
            raise VideoProcessingError(
                AIModerationMessage.MODERATION_JOB_INVALID.value
            )

        try:
            video = await self.video_repo.get_by_id_for_update(video_id)
            moderations = await self.moderation_repo.get_by_video_for_update(video_id)
            moderation = self._find_moderation(
                moderations,
                category,
                model_version,
            )
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)
            if video is None or moderation is None or job is None or event is None:
                raise VideoProcessingError(
                    AIModerationMessage.MODERATION_COMPLETION_DATA_NOT_FOUND.value
                )
            should_abort, mutated = abort_if_job_event_inactive(job, event)
            if should_abort:
                if mutated:
                    await self.db.commit()
                return

            if video.deleted_at is not None:
                moderation.status = AIModerationStatus.FAILED
            elif moderation.status not in (
                SUCCESSFUL_MODERATION_STATUSES
                | {AIModerationStatus.FAILED}
            ):
                await self._save_result(moderation, result)

            if video.deleted_at is None:
                await self.check_ai_moderations(video_id)

            if moderation.status in SUCCESSFUL_MODERATION_STATUSES:
                self._complete_job(job, event)
            else:
                self._fail_job(
                    job,
                    event,
                    AIModerationMessage.VIDEO_ALREADY_FAILED.value,
                )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def mark_moderation_failed(
        self,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        category: AIModerationCategory,
        model_version: str,
        job_name: JobName,
        task_name: str,
        error_message: str,
    ) -> None:
        try:
            video = await self.video_repo.get_by_id_for_update(video_id)
            moderations = await self.moderation_repo.get_by_video_for_update(video_id)
            moderation = self._find_moderation(
                moderations,
                category,
                model_version,
            )
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)

            if event is not None:
                should_abort, mutated = abort_if_job_event_inactive(job, event)
                if should_abort:
                    if mutated:
                        await self.db.commit()
                    return

            if moderation is None:
                if video is not None and video.status == VideoStatus.AI_MODERATING:
                    video.status = VideoStatus.FAILED
                    if video.deleted_at is None:
                        await self.notification_service.create_video_status_notification(
                            recipient_id=video.owner_id,
                            video_id=video.id,
                            notification_type=NotificationType.VIDEO_FAILED,
                            video_caption=video.caption,
                            via_outbox=True,
                        )
            elif moderation.status not in SUCCESSFUL_MODERATION_STATUSES:
                moderation.status = AIModerationStatus.FAILED

            if video is not None and video.deleted_at is None and moderation is not None:
                await self.check_ai_moderations(video_id)

            if moderation is not None and moderation.status in (
                SUCCESSFUL_MODERATION_STATUSES
            ):
                self._complete_job(job, event)
            else:
                self._fail_job(job, event, error_message)

            if event is not None and event.task_name != task_name:
                event.status = OutboxEventStatus.FAILED
                event.payload = None
            if job is not None and job.job_name != job_name:
                job.status = JobStatus.FAILED
                job.error_message = error_message[
                    :VIDEO_JOB_ERROR_MESSAGE_MAX_LENGTH
                ]
                job.completed_at = datetime.now(timezone.utc)

            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def requeue_deferred_moderation_event(
        self,
        *,
        video_id: UUID,
        video_job_id: UUID,
        outbox_event_id: UUID,
        job_name: JobName,
        task_name: str,
    ) -> bool:
        try:
            job = await self.video_job_repo.get_by_id_for_update(video_job_id)
            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)
            if job is None or event is None:
                return False
            should_abort, mutated = abort_if_job_event_inactive(job, event)
            if should_abort:
                if mutated:
                    await self.db.commit()
                return False
            if (
                job.video_id != video_id
                or job.job_name != job_name
                or event.task_name != task_name
                or job.status != JobStatus.PENDING
            ):
                return False

            await self.outbox_repo.expire_if_active(event.id)
            new_event = await self.outbox_repo.create(
                {
                    "task_name": task_name,
                    "payload": {
                        "video_id": str(video_id),
                        "video_job_id": str(video_job_id),
                    },
                    "status": OutboxEventStatus.PENDING,
                }
            )
            job.active_outbox_event_id = new_event.id
            await self.db.commit()
            return True
        except Exception:
            await self.db.rollback()
            raise

    async def _save_result(
        self,
        moderation: AIModeration,
        result: (
            NSFWModerationResult
            | ViolenceModerationResult
            | AudioModerationResult
            | OCRModerationResult
        ),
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
    def _find_moderation(
        moderations: list[AIModeration],
        category: AIModerationCategory,
        model_version: str,
    ) -> AIModeration | None:
        return next(
            (
                moderation
                for moderation in moderations
                if moderation.category == category
                and moderation.model_version == model_version
            ),
            None,
        )

    @staticmethod
    def _complete_job(
        job: VideoJob | None,
        event: OutboxEvent | None,
    ) -> None:
        now = datetime.now(timezone.utc)
        if job is not None:
            job.status = JobStatus.SUCCEEDED
            job.error_message = None
            job.completed_at = now
        if event is not None:
            event.status = OutboxEventStatus.COMPLETED
            event.payload = None

    @staticmethod
    def _fail_job(
        job: VideoJob | None,
        event: OutboxEvent | None,
        error_message: str,
    ) -> None:
        if job is not None:
            job.status = JobStatus.FAILED
            job.error_message = error_message[:VIDEO_JOB_ERROR_MESSAGE_MAX_LENGTH]
            job.completed_at = datetime.now(timezone.utc)
        if event is not None:
            event.status = OutboxEventStatus.FAILED
            event.payload = None
