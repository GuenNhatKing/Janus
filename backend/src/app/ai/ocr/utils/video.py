from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from app.ai.ocr.constants import (
    DEDUP_WINDOW_FRAMES,
    FRAME_STEP,
    FUZZY_SIMILARITY_THRESHOLD,
    GLOBAL_REPEAT_LIMIT,
    MAX_VIDEO_SIDE_LEN,
    MILLISECONDS_PER_SECOND,
)
from app.ai.ocr.utils.engine import OCRTextLine
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


class FrameOCREngine(Protocol):
    def detect_and_recognize(self, frame_bgr: np.ndarray) -> list[OCRTextLine]: ...


@dataclass(frozen=True, slots=True)
class OCRCue:
    start_ms: int
    end_ms: int
    text: str
    score: float
    hits: int = 1


@dataclass(slots=True)
class _ActiveTrack:
    key: str
    text: str
    score: float
    start_ms: int
    end_ms: int
    last_frame_idx: int
    hits: int


def fuzzy_text_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    stripped = "".join(
        char for char in decomposed if unicodedata.category(char) != "Mn"
    )
    stripped = stripped.replace("đ", "d")
    return _NON_ALNUM_RE.sub("", stripped)


def is_fuzzy_duplicate(
    key_a: str,
    key_b: str,
    threshold: float = FUZZY_SIMILARITY_THRESHOLD,
) -> bool:
    if not key_a or not key_b:
        return False
    if key_a == key_b:
        return True
    shorter = min(len(key_a), len(key_b))
    longer = max(len(key_a), len(key_b))
    if shorter / longer < 0.6:
        return False
    return SequenceMatcher(None, key_a, key_b).ratio() >= threshold


class TemporalOCRDeduplicator:
    def __init__(
        self,
        *,
        window_frames: int = DEDUP_WINDOW_FRAMES,
        similarity_threshold: float = FUZZY_SIMILARITY_THRESHOLD,
        global_repeat_limit: int = GLOBAL_REPEAT_LIMIT,
    ) -> None:
        self.window_frames = max(1, window_frames)
        self.similarity_threshold = similarity_threshold
        self.global_repeat_limit = max(1, global_repeat_limit)
        self._active: list[_ActiveTrack] = []
        self._finished: list[_ActiveTrack] = []

    def _evict_expired(self, frame_idx: int) -> None:
        still_active: list[_ActiveTrack] = []
        for track in self._active:
            if frame_idx - track.last_frame_idx > self.window_frames:
                self._finished.append(track)
            else:
                still_active.append(track)
        self._active = still_active

    def add_frame(
        self,
        frame_idx: int,
        start_ms: int,
        end_ms: int,
        detections: Sequence[OCRTextLine],
    ) -> None:
        self._evict_expired(frame_idx)
        if not detections:
            return

        # Collapse duplicate/jittery detections inside the same frame first.
        unique_frame_lines: list[tuple[str, OCRTextLine]] = []
        for line in detections:
            key = fuzzy_text_key(line.text)
            if not key:
                continue
            matched_idx = next(
                (
                    idx
                    for idx, (existing_key, _) in enumerate(unique_frame_lines)
                    if is_fuzzy_duplicate(
                        key,
                        existing_key,
                        self.similarity_threshold,
                    )
                ),
                None,
            )
            if matched_idx is None:
                unique_frame_lines.append((key, line))
            elif line.score > unique_frame_lines[matched_idx][1].score:
                unique_frame_lines[matched_idx] = (key, line)

        for key, line in unique_frame_lines:
            matched_track = next(
                (
                    track
                    for track in self._active
                    if is_fuzzy_duplicate(
                        key,
                        track.key,
                        self.similarity_threshold,
                    )
                ),
                None,
            )
            if matched_track is not None:
                matched_track.end_ms = max(matched_track.end_ms, end_ms)
                matched_track.last_frame_idx = frame_idx
                matched_track.hits += 1
                if line.score > matched_track.score and len(key) >= int(
                    len(matched_track.key) * 0.85
                ):
                    matched_track.text = line.text
                    matched_track.score = line.score
                    matched_track.key = key
            else:
                self._active.append(
                    _ActiveTrack(
                        key=key,
                        text=line.text,
                        score=line.score,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        last_frame_idx=frame_idx,
                        hits=1,
                    )
                )

    def finalize(self) -> list[OCRCue]:
        all_tracks = [*self._finished, *self._active]
        all_tracks.sort(key=lambda track: (track.start_ms, track.last_frame_idx))

        seen_buckets: list[tuple[str, int]] = []
        cues: list[OCRCue] = []
        for track in all_tracks:
            bucket_idx = next(
                (
                    idx
                    for idx, (existing_key, _) in enumerate(seen_buckets)
                    if is_fuzzy_duplicate(
                        track.key,
                        existing_key,
                        self.similarity_threshold,
                    )
                ),
                None,
            )
            if bucket_idx is not None:
                bucket_key, count = seen_buckets[bucket_idx]
                if count >= self.global_repeat_limit:
                    continue
                seen_buckets[bucket_idx] = (bucket_key, count + 1)
            else:
                seen_buckets.append((track.key, 1))

            cues.append(
                OCRCue(
                    start_ms=max(0, track.start_ms),
                    end_ms=max(track.start_ms, track.end_ms),
                    text=track.text,
                    score=track.score,
                    hits=track.hits,
                )
            )
        return cues


def _resize_frame_keep_aspect(
    frame_bgr: np.ndarray,
    max_side_len: int,
) -> np.ndarray:
    height, width = frame_bgr.shape[:2]
    max_side = max(height, width)
    if max_side <= max_side_len:
        return frame_bgr
    scale = max_side_len / float(max_side)
    new_w = max(2, int(round(width * scale)))
    new_h = max(2, int(round(height * scale)))
    return cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)


def extract_video_ocr_cues(
    video_path: str | Path,
    ocr_engine: FrameOCREngine,
    *,
    frame_step: int = FRAME_STEP,
    max_side_len: int = MAX_VIDEO_SIDE_LEN,
    dedup_window_frames: int = DEDUP_WINDOW_FRAMES,
    similarity_threshold: float = FUZZY_SIMILARITY_THRESHOLD,
    global_repeat_limit: int = GLOBAL_REPEAT_LIMIT,
) -> list[OCRCue]:
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise VideoProcessingError(
            AIModerationMessage.OCR_VIDEO_OPEN_FAILED.value.format(path=video_path)
        )

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not np.isfinite(fps) or fps <= 0:
            raise VideoProcessingError(AIModerationMessage.OCR_VIDEO_FPS_INVALID.value)

        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        if width <= 0 or height <= 0:
            raise VideoProcessingError(
                AIModerationMessage.OCR_VIDEO_DIMENSIONS_INVALID.value
            )

        step = max(1, frame_step)
        deduplicator = TemporalOCRDeduplicator(
            window_frames=dedup_window_frames,
            similarity_threshold=similarity_threshold,
            global_repeat_limit=global_repeat_limit,
        )
        frame_idx = 0

        while True:
            success, frame_bgr = capture.read()
            if not success:
                break
            if frame_idx % step == 0:
                prepared = _resize_frame_keep_aspect(frame_bgr, max_side_len)
                detections = ocr_engine.detect_and_recognize(prepared)
                start_ms = max(0, round(frame_idx / fps * MILLISECONDS_PER_SECOND))
                end_ms = max(
                    start_ms,
                    round((frame_idx + step) / fps * MILLISECONDS_PER_SECOND),
                )
                deduplicator.add_frame(frame_idx, start_ms, end_ms, detections)
            frame_idx += 1

        return deduplicator.finalize()
    finally:
        capture.release()
