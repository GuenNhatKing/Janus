from decimal import Decimal
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import numpy as np
import pytest
import torch
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import worker as dispatcher_worker
from app.ai.audio.constants import AUDIO_MODERATION_TASK, AUDIO_QUEUE_NAME
from app.ai.audio.constants import CHECKPOINT_PATH as AUDIO_CHECKPOINT_PATH
from app.ai.audio.main import AudioVideoModerator
from app.ai.audio.utils.asr import ASRSegment, CleanedCue, clean_asr_segments
from app.ai.audio.utils.evidence import (
    merge_flagged_cues,
    resolve_audio_moderation_outcome,
)
from app.ai.audio.utils.model import load_audio_text_predictor
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    OutboxEventStatus,
    VideoStatus,
)
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video
from app.models.video_job import VideoJob
from app.services.ai_moderation_services import AIModerationService
from app.utils.gpu import (
    InsufficientGPUMemoryError,
    ensure_gpu_vram_or_defer,
    gpu_backpressure_key,
)


class _DummyTranscriber:
    def __init__(self, segments: list[ASRSegment]) -> None:
        self.segments = segments

    def transcribe(self, audio: np.ndarray) -> list[ASRSegment]:
        return self.segments


def test_clean_asr_segments_filters_hallucinations_and_repeats() -> None:
    segments = [
        ASRSegment(0.0, 1.0, "   ", 0.0, -0.2),
        ASRSegment(1.0, 2.0, "am thanh nen", 0.8, -1.5),
        ASRSegment(2.0, 3.0, "Cảm ơn các bạn đã xem video", 0.5, -0.6),
        ASRSegment(3.0, 4.0, "Xin chào", 0.0, -0.2),
        ASRSegment(4.0, 5.0, "Xin chào", 0.0, -0.2),
        ASRSegment(5.0, 6.0, "Xin chào", 0.0, -0.2),
        ASRSegment(6.0, 7.0, "Xin chào", 0.0, -0.2),
        ASRSegment(7.0, 9.0, "Hôm nay trời rất đẹp", 0.1, -0.1),
    ]
    cleaned = clean_asr_segments(segments, repeat_limit=3)
    assert [cue.text for cue in cleaned] == [
        "Xin chào",
        "Xin chào",
        "Xin chào",
        "Hôm nay trời rất đẹp",
    ]


def test_merge_flagged_cues_and_outcome_matrix() -> None:
    cues = [
        CleanedCue(1.0, 3.0, "cau mot hai ba bon nam sau bay tam"),
        CleanedCue(8.0, 10.0, "cau hai hai ba bon nam sau bay tam"),
        CleanedCue(30.0, 33.0, "cau ba hai ba bon nam sau bay tam"),
        CleanedCue(34.0, 36.0, "cau bon hai ba bon nam sau bay tam"),
    ]

    # Empty cues -> ALLOW 0.0000
    status, score, evidences = resolve_audio_moderation_outcome(
        cues=[],
        probabilities=[],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=10_000,
        min_words=20,
    )
    assert status == AIModerationStatus.ALLOW
    assert score == Decimal("0.0000")
    assert evidences == ()

    # Single flagged cue with low top3_mean -> REVIEW
    merged = merge_flagged_cues(
        cues=cues,
        probabilities=[0.90, 0.10, 0.05, 0.05],
        flag_threshold=0.5,
        merge_gap_ms=10_000,
    )
    assert len(merged) == 1
    assert merged[0].start_time_ms == 1000
    assert merged[0].end_time_ms == 3000
    assert merged[0].max_score == Decimal("0.9000")

    status, score, evidences = resolve_audio_moderation_outcome(
        cues=cues,
        probabilities=[0.90, 0.10, 0.05, 0.05],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=10_000,
        min_words=20,
    )
    assert status == AIModerationStatus.REVIEW
    assert score == Decimal("0.3500")
    assert len(evidences) == 1

    # Multiple high cues -> BLOCK and merge nearby cues
    status, score, evidences = resolve_audio_moderation_outcome(
        cues=cues,
        probabilities=[0.90, 0.85, 0.95, 0.10],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=10_000,
        min_words=20,
    )
    assert status == AIModerationStatus.BLOCK
    assert score == Decimal("0.9000")
    assert len(evidences) == 2
    assert evidences[0].start_time_ms == 1000
    assert evidences[0].end_time_ms == 10_000
    assert evidences[1].start_time_ms == 30_000
    assert evidences[1].end_time_ms == 33_000


def test_short_text_with_flagged_line_returns_review() -> None:
    cues = [CleanedCue(0.0, 2.0, "câu ngắn nhạy cảm")]
    status, _, evidences = resolve_audio_moderation_outcome(
        cues=cues,
        probabilities=[0.85],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=10_000,
        min_words=20,
    )
    assert status == AIModerationStatus.REVIEW
    assert len(evidences) == 1


@pytest.mark.skipif(
    not AUDIO_CHECKPOINT_PATH.is_file(),
    reason="bigru_audio_best.pth not yet packaged",
)
def test_load_bigru_audio_checkpoint_and_no_audio_stream() -> None:
    predictor = load_audio_text_predictor(
        AUDIO_CHECKPOINT_PATH,
        device=torch.device("cpu"),
    )
    probs = predictor.predict_proba(
        [
            "Hôm nay chúng ta học cách nấu món phở bò thơm ngon cho gia đình.",
            "Anh ấy kéo cô vào phòng khóa cửa lại hôn ngấu nghiến trên giường.",
        ]
    )[:, 1]
    assert float(probs[1]) > float(probs[0])

    moderator = AudioVideoModerator(
        checkpoint_path=AUDIO_CHECKPOINT_PATH,
        device="cpu",
        transcriber=_DummyTranscriber([]),
    )
    with patch(
        "app.ai.audio.main.extract_mono_16k_audio",
        return_value=None,
    ):
        result = moderator.moderate(uuid4(), "silent.mp4")

    assert result.category == AIModerationCategory.AUDIO
    assert result.status == AIModerationStatus.ALLOW
    assert result.max_score == Decimal("0.0000")
    assert result.evidences == ()


@pytest.mark.asyncio
async def test_gpu_vram_guard_sets_backpressure_and_dispatcher_skips() -> None:
    fake_redis = AsyncMock()
    with patch(
        "app.utils.gpu.check_gpu_vram_available",
        return_value=(False, 128, 4096),
    ):
        with pytest.raises(InsufficientGPUMemoryError) as exc_info:
            await ensure_gpu_vram_or_defer(
                {"redis": fake_redis},
                device=torch.device("cuda"),
                queue_name=AUDIO_QUEUE_NAME,
                min_free_mb=512,
                defer_seconds=10,
            )

    assert exc_info.value.free_mb == 128
    assert exc_info.value.required_mb == 512
    fake_redis.set.assert_awaited_once_with(
        gpu_backpressure_key(AUDIO_QUEUE_NAME),
        "1",
        ex=10,
    )

    # Dispatcher skips claiming events when backpressure key is set
    dispatch_redis = AsyncMock()

    async def _exists_side_effect(key: str) -> int:
        if key == f"{AUDIO_QUEUE_NAME}:health-check":
            return 1
        if key == gpu_backpressure_key(AUDIO_QUEUE_NAME):
            return 1
        return 0

    dispatch_redis.exists.side_effect = _exists_side_effect
    await dispatcher_worker._dispatch_queue_events(
        dispatch_redis,
        AUDIO_QUEUE_NAME,
        (AUDIO_MODERATION_TASK,),
        1,
    )
    dispatch_redis.zcard.assert_not_awaited()
    dispatch_redis.enqueue_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_requeue_deferred_moderation_event_keeps_video_alive(
    db_session: AsyncSession,
) -> None:
    user = User(
        email="audio_owner@example.com",
        username="audio_owner",
        display_name="Audio Owner",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    video = Video(
        owner_id=user.id,
        storage_path=f"raw/{user.id}/source.mp4",
        mime_type="video/mp4",
        size_bytes=2048,
        status=VideoStatus.AI_MODERATING,
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)

    service = AIModerationService(db_session)
    await service.schedule_ai_moderations(video, [])
    await db_session.commit()

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(
                    VideoJob.video_id == video.id,
                    VideoJob.job_name == JobName.AUDIO_MODERATING,
                )
            )
        )
        .scalars()
        .all()
    )
    audio_job = jobs[0]
    old_event_id = audio_job.active_outbox_event_id
    assert old_event_id is not None

    requeued = await service.requeue_deferred_moderation_event(
        video_id=video.id,
        video_job_id=audio_job.id,
        outbox_event_id=old_event_id,
        job_name=JobName.AUDIO_MODERATING,
        task_name=AUDIO_MODERATION_TASK,
    )
    assert requeued is True

    await db_session.refresh(video)
    await db_session.refresh(audio_job)
    old_event = await db_session.get(OutboxEvent, old_event_id)
    new_event = await db_session.get(OutboxEvent, audio_job.active_outbox_event_id)

    assert video.status == VideoStatus.AI_MODERATING
    assert audio_job.status == JobStatus.PENDING
    assert old_event is not None and old_event.status == OutboxEventStatus.EXPIRED
    assert new_event is not None and new_event.status == OutboxEventStatus.PENDING
    assert new_event.id != old_event_id
