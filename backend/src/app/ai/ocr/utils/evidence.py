from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from app.ai.ocr.constants import MAX_SCORE, MIN_SCORE, SCORE_PRECISION
from app.ai.ocr.schemas import OCRModerationEvidenceResult
from app.core.enums import AIModerationStatus

if TYPE_CHECKING:
    from app.ai.ocr.utils.video import OCRCue


def to_score_decimal(score: float) -> Decimal:
    clamped = max(MIN_SCORE, min(MAX_SCORE, float(score)))
    return Decimal(str(clamped)).quantize(
        Decimal(SCORE_PRECISION),
        rounding=ROUND_HALF_UP,
    )


def build_context_texts(cues: Sequence[OCRCue], window_size: int) -> list[str]:
    half = max(1, window_size) // 2
    contexts: list[str] = []
    for idx in range(len(cues)):
        low = max(0, idx - half)
        high = min(len(cues), idx + half + 1)
        contexts.append(" ".join(cue.text for cue in cues[low:high]))
    return contexts


def merge_flagged_cues(
    cues: Sequence[OCRCue],
    probabilities: Sequence[float],
    flag_threshold: float,
    merge_gap_ms: int,
) -> tuple[OCRModerationEvidenceResult, ...]:
    evidences: list[tuple[int, int, float]] = []

    for cue, probability in zip(cues, probabilities, strict=True):
        if probability < flag_threshold:
            continue
        start_ms = max(0, cue.start_ms)
        end_ms = max(start_ms, cue.end_ms)

        if evidences and start_ms - evidences[-1][1] <= merge_gap_ms:
            prev_start, prev_end, prev_max = evidences[-1]
            evidences[-1] = (
                prev_start,
                max(prev_end, end_ms),
                max(prev_max, float(probability)),
            )
        else:
            evidences.append((start_ms, end_ms, float(probability)))

    return tuple(
        OCRModerationEvidenceResult(
            start_time_ms=start_ms,
            end_time_ms=end_ms,
            max_score=to_score_decimal(max_score),
        )
        for start_ms, end_ms, max_score in evidences
    )


def resolve_ocr_moderation_outcome(
    *,
    cues: Sequence[OCRCue],
    probabilities: Sequence[float],
    topk: int,
    line_flag_threshold: float,
    review_threshold: float,
    block_threshold: float,
    merge_gap_ms: int,
    min_words: int,
) -> tuple[
    AIModerationStatus,
    Decimal,
    tuple[OCRModerationEvidenceResult, ...],
]:
    if not cues:
        return AIModerationStatus.ALLOW, to_score_decimal(MIN_SCORE), ()

    word_count = sum(len(cue.text.split()) for cue in cues)
    k = max(1, min(topk, len(cues)))
    top_scores = sorted((float(p) for p in probabilities), reverse=True)[:k]
    topk_mean = sum(top_scores) / k

    has_flagged = any(float(p) >= line_flag_threshold for p in probabilities)
    evidences = merge_flagged_cues(
        cues=cues,
        probabilities=probabilities,
        flag_threshold=line_flag_threshold,
        merge_gap_ms=merge_gap_ms,
    )

    if word_count < min_words:
        if has_flagged or topk_mean >= review_threshold:
            return (
                AIModerationStatus.REVIEW,
                to_score_decimal(topk_mean),
                evidences,
            )
        return AIModerationStatus.ALLOW, to_score_decimal(topk_mean), ()

    if topk_mean >= block_threshold:
        return (
            AIModerationStatus.BLOCK,
            to_score_decimal(topk_mean),
            evidences,
        )
    if topk_mean >= review_threshold or has_flagged:
        return (
            AIModerationStatus.REVIEW,
            to_score_decimal(topk_mean),
            evidences,
        )
    return AIModerationStatus.ALLOW, to_score_decimal(topk_mean), ()
