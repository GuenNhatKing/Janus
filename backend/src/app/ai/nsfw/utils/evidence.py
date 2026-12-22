from decimal import Decimal, ROUND_HALF_UP

from app.ai.nsfw.constants import (
    MAX_SCORE,
    MERGE_GAP_MS,
    MIN_SCORE,
    SCORE_PRECISION,
)
from app.ai.nsfw.schemas import NSFWModerationEvidenceResult


def to_score_decimal(score: float) -> Decimal:
    clamped_score = min(max(score, MIN_SCORE), MAX_SCORE)
    return Decimal(str(clamped_score)).quantize(
        Decimal(SCORE_PRECISION),
        rounding=ROUND_HALF_UP,
    )


def merge_evidences(
    flagged_points: list[tuple[int, float]],
    merge_gap_ms: int = MERGE_GAP_MS,
) -> tuple[NSFWModerationEvidenceResult, ...]:
    if not flagged_points:
        return ()

    evidences: list[NSFWModerationEvidenceResult] = []
    segment_start_ms, segment_max_score = flagged_points[0]
    segment_end_ms = segment_start_ms

    for timestamp_ms, score in flagged_points[1:]:
        if timestamp_ms - segment_end_ms < merge_gap_ms:
            segment_end_ms = max(segment_end_ms, timestamp_ms)
            segment_max_score = max(segment_max_score, score)
            continue

        evidences.append(
            NSFWModerationEvidenceResult(
                start_time_ms=segment_start_ms,
                end_time_ms=segment_end_ms,
                max_score=to_score_decimal(segment_max_score),
            )
        )
        segment_start_ms = timestamp_ms
        segment_end_ms = timestamp_ms
        segment_max_score = score

    evidences.append(
        NSFWModerationEvidenceResult(
            start_time_ms=segment_start_ms,
            end_time_ms=segment_end_ms,
            max_score=to_score_decimal(segment_max_score),
        )
    )
    return tuple(evidences)
