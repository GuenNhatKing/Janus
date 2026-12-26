import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import MAX_VIDEO_JOB_TRIES, VIDEO_PROCESSING_TASK
from app.core.db_session import AsyncSessionLocal
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    NotificationType,
    OutboxEventStatus,
    VideoStatus,
)
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.video import Video
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video_job import VideoJobRepository
from app.repositories.worker_node import WorkerNodeRepository
from app.services.ai_moderation_services import (
    AI_JOB_CONFIG,
    SUCCESSFUL_MODERATION_STATUSES,
)
from app.services.notification_services import NotificationService
from app.services.worker_heartbeat_services import (
    ensure_utc,
    resolve_worker_node_online_state,
)

logger = logging.getLogger(__name__)

RECOVERY_JOB_CONFIG: dict[
    JobName,
    tuple[AIModerationCategory | None, str | None, str],
] = {
    JobName.TRANSCODING: (None, None, VIDEO_PROCESSING_TASK),
    **AI_JOB_CONFIG,
}


class StaleJobRecoveryService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.video_job_repo = VideoJobRepository(db)
        self.moderation_repo = AIModerationRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.worker_node_repo = WorkerNodeRepository(db)
        self.notification_service = NotificationService(db)

    async def _get_online_active_job_ids(self, now: datetime) -> set[str]:
        timeout = settings.worker_heartbeat_timeout_seconds
        nodes = await self.worker_node_repo.list_all()
        active_ids: set[str] = set()
        for node in nodes:
            _, is_online, _, _ = resolve_worker_node_online_state(
                node=node,
                now=now,
                timeout_seconds=timeout,
            )
            if is_online and node.current_job_id:
                active_ids.add(node.current_job_id)
        return active_ids

    async def _recover_single_video(
        self,
        video_id: UUID,
        now: datetime,
        active_job_ids: set[str],
    ) -> tuple[int, int]:
        orphan_timeout = settings.worker_orphan_job_timeout_seconds
        hard_timeout = settings.worker_running_job_timeout_seconds

        requeued = 0
        failed = 0

        try:
            # Lock order: Video -> AIModeration -> VideoJob -> OutboxEvent
            video_stmt = (
                select(Video)
                .where(Video.id == video_id)
                .with_for_update(skip_locked=True)
            )
            video = (await self.db.execute(video_stmt)).scalar_one_or_none()
            if video is None:
                return 0, 0

            moderations = await self.moderation_repo.get_by_video_for_update(video_id)
            jobs = await self.video_job_repo.get_running_by_video_id_for_update(
                video_id
            )
            if not jobs:
                return 0, 0

            changed = False
            for job in jobs:
                config = RECOVERY_JOB_CONFIG.get(job.job_name)
                if config is None:
                    continue

                started_at = ensure_utc(job.started_at or job.created_at)
                elapsed_seconds = (now - started_at).total_seconds()
                active_event_str = (
                    str(job.active_outbox_event_id)
                    if job.active_outbox_event_id is not None
                    else None
                )
                is_held_by_online_worker = (
                    active_event_str is not None and active_event_str in active_job_ids
                )
                is_hard_timeout = elapsed_seconds >= hard_timeout
                is_orphan_timeout = (
                    elapsed_seconds >= orphan_timeout and not is_held_by_online_worker
                )
                if not is_hard_timeout and not is_orphan_timeout:
                    continue

                changed = True
                await self.outbox_repo.expire_if_active(job.active_outbox_event_id)

                category, model_version, task_name = config
                moderation: AIModeration | None = None
                if category is not None and model_version is not None:
                    moderation = next(
                        (
                            item
                            for item in moderations
                            if item.category == category
                            and item.model_version == model_version
                        ),
                        None,
                    )

                if video.deleted_at is not None:
                    job.status = JobStatus.FAILED
                    job.error_message = "Video đã bị xóa khi tác vụ đang chạy."
                    job.completed_at = now
                    if moderation is not None:
                        moderation.status = AIModerationStatus.FAILED
                    failed += 1
                    continue

                expected_video_status = (
                    VideoStatus.TRANSCODING
                    if job.job_name == JobName.TRANSCODING
                    else VideoStatus.AI_MODERATING
                )
                if video.status != expected_video_status:
                    job.status = JobStatus.FAILED
                    job.error_message = "Tác vụ bị kẹt và không còn hợp lệ để chạy lại."
                    job.completed_at = now
                    if (
                        moderation is not None
                        and moderation.status not in SUCCESSFUL_MODERATION_STATUSES
                    ):
                        moderation.status = AIModerationStatus.FAILED
                    failed += 1
                    continue

                if job.retry_count >= MAX_VIDEO_JOB_TRIES:
                    reason = (
                        "Tác vụ bị treo hoặc vượt quá thời gian xử lý "
                        f"sau {job.retry_count} lần thử."
                    )
                    job.status = JobStatus.FAILED
                    job.error_message = reason
                    job.completed_at = now
                    if moderation is not None:
                        moderation.status = AIModerationStatus.FAILED
                    previous_status = video.status
                    video.status = VideoStatus.FAILED
                    if previous_status != VideoStatus.FAILED:
                        notif = self.notification_service
                        await notif.create_video_status_notification(
                            recipient_id=video.owner_id,
                            video_id=video.id,
                            notification_type=NotificationType.VIDEO_FAILED,
                            video_caption=video.caption,
                            reason=reason,
                            via_outbox=True,
                        )
                    failed += 1
                    continue

                if moderation is not None:
                    await self.db.execute(
                        delete(AIModerationEvidence).where(
                            AIModerationEvidence.ai_moderation_id == moderation.id,
                        )
                    )
                    moderation.status = AIModerationStatus.PENDING
                    moderation.max_score = None

                job.status = JobStatus.PENDING
                job.started_at = None
                job.completed_at = None
                job.error_message = None

                new_event = await self.outbox_repo.create(
                    {
                        "task_name": task_name,
                        "payload": {
                            "video_id": str(video.id),
                            "video_job_id": str(job.id),
                        },
                        "status": OutboxEventStatus.PENDING,
                    }
                )
                job.active_outbox_event_id = new_event.id
                requeued += 1

            if changed:
                await self.db.commit()
            return requeued, failed
        except Exception:
            await self.db.rollback()
            logger.exception("Could not recover stale jobs for video %s", video_id)
            return 0, 0

    async def recover_stale_jobs(self) -> tuple[int, int]:
        now = datetime.now(timezone.utc)
        orphan_cutoff = now - timedelta(
            seconds=settings.worker_orphan_job_timeout_seconds
        )
        candidate_video_ids = await self.video_job_repo.get_stale_running_video_ids(
            orphan_cutoff
        )
        if not candidate_video_ids:
            return 0, 0

        active_job_ids = await self._get_online_active_job_ids(now)
        total_requeued = 0
        total_failed = 0
        for video_id in candidate_video_ids:
            requeued, failed = await self._recover_single_video(
                video_id,
                now,
                active_job_ids,
            )
            total_requeued += requeued
            total_failed += failed

        if total_requeued or total_failed:
            logger.info(
                "Recovered stale video jobs: requeued=%s failed=%s",
                total_requeued,
                total_failed,
            )
        return total_requeued, total_failed


async def recover_stale_video_jobs(ctx: dict[str, Any]) -> None:
    async with AsyncSessionLocal() as db:
        await StaleJobRecoveryService(db).recover_stale_jobs()
