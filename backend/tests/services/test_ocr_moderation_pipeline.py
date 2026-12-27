from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import cv2
import numpy as np
import pytest
import torch

import worker as dispatcher_worker
from app.ai.ocr.constants import (
    DET_MODEL_PATH,
    OCR_MODERATION_TASK,
    OCR_QUEUE_NAME,
    REC_DICT_PATH,
    REC_MODEL_PATH,
    TEXT_CLASSIFIER_PATH,
)
from app.ai.ocr.main import OCRVideoModerator
from app.ai.ocr.utils.engine import OCRTextLine, OnnxPaddleOCREngine
from app.ai.ocr.utils.evidence import resolve_ocr_moderation_outcome
from app.ai.ocr.utils.video import OCRCue, TemporalOCRDeduplicator
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.utils.gpu import (
    InsufficientGPUMemoryError,
    ensure_gpu_vram_or_defer,
    gpu_backpressure_key,
)


class _DummyOCREngine:
    def __init__(self, lines: list[OCRTextLine]) -> None:
        self.lines = lines

    def detect_and_recognize(self, frame_bgr: np.ndarray) -> list[OCRTextLine]:
        return self.lines


def _write_synthetic_video(
    path: Path,
    frames: list[np.ndarray],
    fps: float = 10.0,
) -> None:
    height, width = frames[0].shape[:2]
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height),
    )
    assert writer.isOpened()
    try:
        for frame in frames:
            writer.write(frame)
    finally:
        writer.release()


def test_temporal_ocr_deduplicator_collapses_fuzzy_and_keeps_flash() -> None:
    dedup = TemporalOCRDeduplicator(
        window_frames=30,
        similarity_threshold=0.78,
        global_repeat_limit=3,
    )
    # Multi-frame jittery watermark collapses into one cue.
    dedup.add_frame(0, 0, 33, [OCRTextLine("TikTok @janus_test", 0.80)])
    dedup.add_frame(1, 33, 66, [OCRTextLine("TikT0k @janus_test", 0.72)])
    dedup.add_frame(2, 66, 99, [OCRTextLine("TikTok @janus_test", 0.94)])

    # 1-frame flash text is preserved cleanly!
    dedup.add_frame(5, 166, 199, [OCRTextLine("BI MAT 1 FRAME", 0.88)])

    cues = dedup.finalize()
    assert len(cues) == 2
    assert cues[0].text == "TikTok @janus_test"
    assert cues[0].score == 0.94
    assert cues[0].hits == 3
    assert cues[0].start_ms == 0
    assert cues[0].end_ms == 99
    assert cues[1].text == "BI MAT 1 FRAME"
    assert cues[1].hits == 1


def test_resolve_ocr_moderation_outcome_matrix() -> None:
    # No text -> ALLOW 0.0000
    status, score, evidences = resolve_ocr_moderation_outcome(
        cues=[],
        probabilities=[],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=3000,
        min_words=6,
    )
    assert status == AIModerationStatus.ALLOW
    assert score == Decimal("0.0000")
    assert evidences == ()

    # 1-frame explicit flash -> REVIEW
    flash_cues = [OCRCue(1000, 1033, "dong ngan", 0.9)]
    status, score, evidences = resolve_ocr_moderation_outcome(
        cues=flash_cues,
        probabilities=[0.92],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=3000,
        min_words=6,
    )
    assert status == AIModerationStatus.REVIEW
    assert len(evidences) == 1
    assert evidences[0].start_time_ms == 1000
    assert evidences[0].end_time_ms == 1033

    # Sustained unsafe captions -> BLOCK and merge nearby cues
    cues = [
        OCRCue(0, 1000, "cau mot hai ba", 0.95),
        OCRCue(2000, 3000, "cau hai hai ba", 0.91),
        OCRCue(10000, 11000, "cau ba hai ba", 0.88),
    ]
    status, score, evidences = resolve_ocr_moderation_outcome(
        cues=cues,
        probabilities=[0.95, 0.90, 0.85],
        topk=3,
        line_flag_threshold=0.5,
        review_threshold=0.4,
        block_threshold=0.7,
        merge_gap_ms=3000,
        min_words=6,
    )
    assert status == AIModerationStatus.BLOCK
    assert score == Decimal("0.9000")
    assert len(evidences) == 2
    assert evidences[0].start_time_ms == 0
    assert evidences[0].end_time_ms == 3000
    assert evidences[1].start_time_ms == 10000


@pytest.mark.skipif(
    not (
        DET_MODEL_PATH.is_file()
        and REC_MODEL_PATH.is_file()
        and REC_DICT_PATH.is_file()
        and TEXT_CLASSIFIER_PATH.is_file()
    ),
    reason="OCR ONNX or BiGRU text checkpoint not yet packaged",
)
def test_onnx_ocr_engine_and_moderator_synthetic_videos(tmp_path: Path) -> None:
    blank_video = tmp_path / "blank.mp4"
    _write_synthetic_video(
        blank_video,
        [np.full((240, 480, 3), 255, dtype=np.uint8) for _ in range(3)],
    )

    text_frame = np.full((240, 800, 3), 255, dtype=np.uint8)
    cv2.putText(
        text_frame,
        "HELLO JANUS TEST",
        (40, 130),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.4,
        (0, 0, 0),
        2,
        cv2.LINE_AA,
    )
    text_video = tmp_path / "hello.mp4"
    _write_synthetic_video(text_video, [text_frame for _ in range(3)])

    engine = OnnxPaddleOCREngine(device="cpu")
    detected = engine.detect_and_recognize(text_frame)
    assert any("HELLO" in line.text.upper() for line in detected)

    moderator = OCRVideoModerator(
        device="cpu",
        frame_step=1,
        ocr_engine=engine,
    )
    blank_res = moderator.moderate(uuid4(), blank_video)
    assert blank_res.category == AIModerationCategory.OCR
    assert blank_res.status == AIModerationStatus.ALLOW
    assert blank_res.max_score == Decimal("0.0000")
    assert blank_res.evidences == ()

    text_res = moderator.moderate(uuid4(), text_video)
    assert text_res.category == AIModerationCategory.OCR
    assert text_res.status == AIModerationStatus.ALLOW


@pytest.mark.asyncio
async def test_ocr_gpu_vram_backpressure_skips_dispatch() -> None:
    fake_redis = AsyncMock()
    with patch(
        "app.utils.gpu.check_gpu_vram_available",
        return_value=(False, 100, 4096),
    ):
        with pytest.raises(InsufficientGPUMemoryError):
            await ensure_gpu_vram_or_defer(
                {"redis": fake_redis},
                device=torch.device("cuda"),
                queue_name=OCR_QUEUE_NAME,
                min_free_mb=450,
                defer_seconds=10,
            )

    fake_redis.set.assert_awaited_once_with(
        gpu_backpressure_key(OCR_QUEUE_NAME),
        "1",
        ex=10,
    )

    dispatch_redis = AsyncMock()

    async def _exists_side_effect(key: str) -> int:
        if key in {
            f"{OCR_QUEUE_NAME}:health-check",
            gpu_backpressure_key(OCR_QUEUE_NAME),
        }:
            return 1
        return 0

    dispatch_redis.exists.side_effect = _exists_side_effect
    await dispatcher_worker._dispatch_queue_events(
        dispatch_redis,
        OCR_QUEUE_NAME,
        (OCR_MODERATION_TASK,),
        1,
    )
    dispatch_redis.zcard.assert_not_awaited()
    dispatch_redis.enqueue_job.assert_not_awaited()
