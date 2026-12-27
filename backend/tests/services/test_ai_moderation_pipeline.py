from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.audio.constants import AUDIO_MODERATION_TASK
from app.ai.audio.constants import MODEL_VERSION as AUDIO_MODEL_VERSION
from app.ai.audio.schemas import AudioModerationResult
from app.ai.nsfw.constants import MODEL_VERSION as NSFW_MODEL_VERSION
from app.ai.nsfw.constants import NSFW_MODERATION_TASK
from app.ai.nsfw.schemas import NSFWModerationEvidenceResult, NSFWModerationResult
from app.ai.ocr.constants import MODEL_VERSION as OCR_MODEL_VERSION
from app.ai.ocr.constants import OCR_MODERATION_TASK
from app.ai.ocr.schemas import OCRModerationResult
from app.ai.violence.constants import MODEL_VERSION as VIOLENCE_MODEL_VERSION
from app.ai.violence.constants import VIOLENCE_MODERATION_TASK
from app.ai.violence.schemas import (
    ViolenceModerationEvidenceResult,
    ViolenceModerationResult,
)
from app.core.constants import VIDEO_EMBEDDING_SYNC_TASK, VIDEO_FEED_SYNC_TASK
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    OutboxEventStatus,
    VideoStatus,
)
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video
from app.models.video_job import VideoJob
from app.services.ai_moderation_services import AIModerationService


class FakeModerator:
    def __init__(
        self,
        result: (
            NSFWModerationResult
            | ViolenceModerationResult
            | AudioModerationResult
            | OCRModerationResult
        ),
    ) -> None:
        self.result = result
        self.calls: int = 0

    def moderate(
        self, video_id: UUID, video_path: str
    ) -> (
        NSFWModerationResult
        | ViolenceModerationResult
        | AudioModerationResult
        | OCRModerationResult
    ):
        self.calls += 1
        return self.result


async def _create_ai_moderating_video(db_session: AsyncSession) -> Video:
    user = User(
        email="creator@example.com",
        username="creator",
        display_name="Creator",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    video = Video(
        owner_id=user.id,
        storage_path=f"raw/{user.id}/source.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=VideoStatus.AI_MODERATING,
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)
    return video


@pytest.mark.asyncio
async def test_schedule_and_allow_both_publishes_video(db_session: AsyncSession):
    video = await _create_ai_moderating_video(db_session)
    service = AIModerationService(db_session)

    await service.schedule_ai_moderations(video, [])
    await db_session.commit()

    # Gọi lại schedule khi đã tạo đủ -> idempotent
    existing = (
        (
            await db_session.execute(
                select(AIModeration).where(AIModeration.video_id == video.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(existing) == 4
    await service.schedule_ai_moderations(video, list(existing))
    await db_session.commit()

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(VideoJob.video_id == video.id)
            )
        )
        .scalars()
        .all()
    )
    events = (await db_session.execute(select(OutboxEvent))).scalars().all()
    assert len(jobs) == 4
    assert len(events) == 4

    nsfw_job = next(j for j in jobs if j.job_name == JobName.NSFW_MODERATING)
    nsfw_event = next(e for e in events if e.task_name == NSFW_MODERATION_TASK)
    violence_job = next(j for j in jobs if j.job_name == JobName.VIOLENCE_MODERATING)
    violence_event = next(e for e in events if e.task_name == VIOLENCE_MODERATION_TASK)
    audio_job = next(j for j in jobs if j.job_name == JobName.AUDIO_MODERATING)
    audio_event = next(e for e in events if e.task_name == AUDIO_MODERATION_TASK)
    ocr_job = next(j for j in jobs if j.job_name == JobName.OCR_MODERATING)
    ocr_event = next(e for e in events if e.task_name == OCR_MODERATION_TASK)

    nsfw_mod = FakeModerator(
        NSFWModerationResult(
            video_id=video.id,
            category=AIModerationCategory.NSFW,
            status=AIModerationStatus.ALLOW,
            max_score=Decimal("0.1000"),
            review_threshold=Decimal("0.5000"),
            block_threshold=Decimal("0.8500"),
            model_version=NSFW_MODEL_VERSION,
            evidences=(
                NSFWModerationEvidenceResult(
                    start_time_ms=0, end_time_ms=1000, max_score=Decimal("0.1000")
                ),
            ),
        )
    )
    await service.process_moderation(
        video_id=video.id,
        video_job_id=nsfw_job.id,
        outbox_event_id=nsfw_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.NSFW,
        model_version=NSFW_MODEL_VERSION,
        job_name=JobName.NSFW_MODERATING,
        task_name=NSFW_MODERATION_TASK,
        moderator=nsfw_mod,
    )

    # Mới xong 1 nhánh -> video vẫn đang AI_MODERATING
    await db_session.refresh(video)
    assert video.status == VideoStatus.AI_MODERATING

    # Giao lặp message NSFW đã COMPLETED -> bỏ qua, không gọi lại model
    await service.process_moderation(
        video_id=video.id,
        video_job_id=nsfw_job.id,
        outbox_event_id=nsfw_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.NSFW,
        model_version=NSFW_MODEL_VERSION,
        job_name=JobName.NSFW_MODERATING,
        task_name=NSFW_MODERATION_TASK,
        moderator=nsfw_mod,
    )
    assert nsfw_mod.calls == 1

    # Nhánh VIOLENCE cũng ALLOW nhưng còn nhánh AUDIO -> video vẫn AI_MODERATING
    violence_mod = FakeModerator(
        ViolenceModerationResult(
            video_id=video.id,
            category=AIModerationCategory.VIOLENCE,
            status=AIModerationStatus.ALLOW,
            max_score=Decimal("0.0500"),
            review_threshold=Decimal("0.5000"),
            block_threshold=Decimal("0.8500"),
            model_version=VIOLENCE_MODEL_VERSION,
            evidences=(),
        )
    )
    await service.process_moderation(
        video_id=video.id,
        video_job_id=violence_job.id,
        outbox_event_id=violence_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.VIOLENCE,
        model_version=VIOLENCE_MODEL_VERSION,
        job_name=JobName.VIOLENCE_MODERATING,
        task_name=VIOLENCE_MODERATION_TASK,
        moderator=violence_mod,
    )
    await db_session.refresh(video)
    assert video.status == VideoStatus.AI_MODERATING

    # Nhánh AUDIO cũng ALLOW nhưng còn nhánh OCR -> video vẫn AI_MODERATING
    audio_mod = FakeModerator(
        AudioModerationResult(
            video_id=video.id,
            category=AIModerationCategory.AUDIO,
            status=AIModerationStatus.ALLOW,
            max_score=Decimal("0.0200"),
            review_threshold=Decimal("0.4000"),
            block_threshold=Decimal("0.7000"),
            model_version=AUDIO_MODEL_VERSION,
            evidences=(),
        )
    )
    await service.process_moderation(
        video_id=video.id,
        video_job_id=audio_job.id,
        outbox_event_id=audio_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.AUDIO,
        model_version=AUDIO_MODEL_VERSION,
        job_name=JobName.AUDIO_MODERATING,
        task_name=AUDIO_MODERATION_TASK,
        moderator=audio_mod,
    )
    await db_session.refresh(video)
    assert video.status == VideoStatus.AI_MODERATING

    # Nhánh OCR cũng ALLOW -> video chuyển sang PUBLISHED
    ocr_mod = FakeModerator(
        OCRModerationResult(
            video_id=video.id,
            category=AIModerationCategory.OCR,
            status=AIModerationStatus.ALLOW,
            max_score=Decimal("0.0100"),
            review_threshold=Decimal("0.4000"),
            block_threshold=Decimal("0.7000"),
            model_version=OCR_MODEL_VERSION,
            evidences=(),
        )
    )
    await service.process_moderation(
        video_id=video.id,
        video_job_id=ocr_job.id,
        outbox_event_id=ocr_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.OCR,
        model_version=OCR_MODEL_VERSION,
        job_name=JobName.OCR_MODERATING,
        task_name=OCR_MODERATION_TASK,
        moderator=ocr_mod,
    )

    await db_session.refresh(video)
    await db_session.refresh(nsfw_job)
    await db_session.refresh(nsfw_event)
    assert video.status == VideoStatus.PUBLISHED
    assert video.published_at is not None
    assert nsfw_job.status == JobStatus.SUCCEEDED
    assert nsfw_event.status == OutboxEventStatus.COMPLETED

    feed_sync_events = (
        (
            await db_session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.task_name == VIDEO_FEED_SYNC_TASK
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(feed_sync_events) == 1
    assert feed_sync_events[0].status == OutboxEventStatus.PENDING
    assert feed_sync_events[0].payload == {"video_id": str(video.id)}

    embedding_sync_events = (
        (
            await db_session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.task_name == VIDEO_EMBEDDING_SYNC_TASK
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(embedding_sync_events) == 1
    assert embedding_sync_events[0].status == OutboxEventStatus.PENDING
    assert embedding_sync_events[0].payload == {"video_id": str(video.id)}

    evidences = (await db_session.execute(select(AIModerationEvidence))).scalars().all()
    assert len(evidences) == 1
    assert evidences[0].start_time_ms == 0
    assert evidences[0].end_time_ms == 1000


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "nsfw_status,violence_status,audio_status,ocr_status,expected_video_status",
    [
        (
            AIModerationStatus.ALLOW,
            AIModerationStatus.REVIEW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            VideoStatus.PENDING_REVIEW,
        ),
        (
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.REVIEW,
            VideoStatus.PENDING_REVIEW,
        ),
        (
            AIModerationStatus.REVIEW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.BLOCK,
            VideoStatus.REJECTED,
        ),
        (
            AIModerationStatus.REVIEW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.BLOCK,
            AIModerationStatus.ALLOW,
            VideoStatus.REJECTED,
        ),
        (
            AIModerationStatus.BLOCK,
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            AIModerationStatus.ALLOW,
            VideoStatus.REJECTED,
        ),
    ],
)
async def test_check_ai_moderations_status_matrix(
    db_session: AsyncSession,
    nsfw_status: AIModerationStatus,
    violence_status: AIModerationStatus,
    audio_status: AIModerationStatus,
    ocr_status: AIModerationStatus,
    expected_video_status: VideoStatus,
):
    video = await _create_ai_moderating_video(db_session)
    service = AIModerationService(db_session)
    await service.schedule_ai_moderations(video, [])
    await db_session.commit()

    moderations = (
        (
            await db_session.execute(
                select(AIModeration).where(AIModeration.video_id == video.id)
            )
        )
        .scalars()
        .all()
    )
    for mod in moderations:
        if mod.category == AIModerationCategory.NSFW:
            mod.status = nsfw_status
        elif mod.category == AIModerationCategory.VIOLENCE:
            mod.status = violence_status
        elif mod.category == AIModerationCategory.AUDIO:
            mod.status = audio_status
        else:
            mod.status = ocr_status
        mod.max_score = Decimal("0.7500")
    await db_session.commit()

    await service.check_ai_moderations(video.id)
    await db_session.commit()
    await db_session.refresh(video)
    assert video.status == expected_video_status

    feed_sync_events = (
        (
            await db_session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.task_name == VIDEO_FEED_SYNC_TASK
                )
            )
        )
        .scalars()
        .all()
    )
    assert feed_sync_events == []


@pytest.mark.asyncio
async def test_mark_moderation_failed_sets_video_failed(db_session: AsyncSession):
    video = await _create_ai_moderating_video(db_session)
    service = AIModerationService(db_session)
    await service.schedule_ai_moderations(video, [])
    await db_session.commit()

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(VideoJob.video_id == video.id)
            )
        )
        .scalars()
        .all()
    )
    events = (await db_session.execute(select(OutboxEvent))).scalars().all()
    nsfw_job = next(j for j in jobs if j.job_name == JobName.NSFW_MODERATING)
    nsfw_event = next(e for e in events if e.task_name == NSFW_MODERATION_TASK)

    await service.mark_moderation_failed(
        video_id=video.id,
        video_job_id=nsfw_job.id,
        outbox_event_id=nsfw_event.id,
        category=AIModerationCategory.NSFW,
        model_version=NSFW_MODEL_VERSION,
        job_name=JobName.NSFW_MODERATING,
        task_name=NSFW_MODERATION_TASK,
        error_message="boom",
    )

    await db_session.refresh(video)
    await db_session.refresh(nsfw_job)
    await db_session.refresh(nsfw_event)
    assert video.status == VideoStatus.FAILED
    assert nsfw_job.status == JobStatus.FAILED
    assert nsfw_job.error_message == "boom"
    assert nsfw_event.status == OutboxEventStatus.FAILED


@pytest.mark.asyncio
async def test_violence_evidence_dataclass_persistence(db_session: AsyncSession):
    video = await _create_ai_moderating_video(db_session)
    service = AIModerationService(db_session)
    await service.schedule_ai_moderations(video, [])
    await db_session.commit()

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(VideoJob.video_id == video.id)
            )
        )
        .scalars()
        .all()
    )
    events = (await db_session.execute(select(OutboxEvent))).scalars().all()
    v_job = next(j for j in jobs if j.job_name == JobName.VIOLENCE_MODERATING)
    v_event = next(e for e in events if e.task_name == VIOLENCE_MODERATION_TASK)

    v_mod = FakeModerator(
        ViolenceModerationResult(
            video_id=video.id,
            category=AIModerationCategory.VIOLENCE,
            status=AIModerationStatus.REVIEW,
            max_score=Decimal("0.6500"),
            review_threshold=Decimal("0.5000"),
            block_threshold=Decimal("0.8500"),
            model_version=VIOLENCE_MODEL_VERSION,
            evidences=(
                ViolenceModerationEvidenceResult(
                    start_time_ms=1000, end_time_ms=3000, max_score=Decimal("0.6500")
                ),
            ),
        )
    )
    await service.process_moderation(
        video_id=video.id,
        video_job_id=v_job.id,
        outbox_event_id=v_event.id,
        video_path="dummy.mp4",
        category=AIModerationCategory.VIOLENCE,
        model_version=VIOLENCE_MODEL_VERSION,
        job_name=JobName.VIOLENCE_MODERATING,
        task_name=VIOLENCE_MODERATION_TASK,
        moderator=v_mod,
    )

    evidences = (await db_session.execute(select(AIModerationEvidence))).scalars().all()
    assert len(evidences) == 1
    assert evidences[0].start_time_ms == 1000
    assert evidences[0].end_time_ms == 3000
    assert evidences[0].max_score == Decimal("0.6500")
