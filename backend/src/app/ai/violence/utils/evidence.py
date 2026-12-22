from decimal import ROUND_HALF_UP, Decimal

from app.ai.violence.constants import (
    MAX_SCORE,
    MIN_SCORE,
    SCORE_PRECISION,
)
from app.ai.violence.schemas import ViolenceModerationEvidenceResult


def to_score_decimal(score: float) -> Decimal:
    clamped_score = min(max(score, MIN_SCORE), MAX_SCORE)
    return Decimal(str(clamped_score)).quantize(
        Decimal(SCORE_PRECISION),
        rounding=ROUND_HALF_UP,
    )


def merge_clip_evidences(
    flagged_clips: list[tuple[int, int, float]],
    merge_gap_ms: int,
) -> tuple[ViolenceModerationEvidenceResult, ...]:
    if not flagged_clips:
        return ()

    evidences: list[ViolenceModerationEvidenceResult] = []
    segment_start_ms, segment_end_ms, segment_max_score = flagged_clips[0]

    for start_ms, end_ms, score in flagged_clips[1:]:
        if start_ms - segment_end_ms <= merge_gap_ms:
            segment_end_ms = max(segment_end_ms, end_ms)
            segment_max_score = max(segment_max_score, score)
            continue

        evidences.append(
            ViolenceModerationEvidenceResult(
                start_time_ms=segment_start_ms,
                end_time_ms=segment_end_ms,
                max_score=to_score_decimal(segment_max_score),
            )
        )
        segment_start_ms = start_ms
        segment_end_ms = end_ms
        segment_max_score = score

    evidences.append(
        ViolenceModerationEvidenceResult(
            start_time_ms=segment_start_ms,
            end_time_ms=segment_end_ms,
            max_score=to_score_decimal(segment_max_score),
        )
    )
    return tuple(evidences)
