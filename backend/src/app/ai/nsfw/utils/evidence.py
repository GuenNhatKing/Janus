from decimal import Decimal, ROUND_HALF_UP

from app.ai.nsfw.schemas import NSFWModerationEvidenceResult

_SCORE_QUANT = Decimal("0.0001")


def to_score_decimal(score: float) -> Decimal:
    clamped = min(max(score, 0.0), 1.0)
    return Decimal(str(clamped)).quantize(
        _SCORE_QUANT,
        rounding=ROUND_HALF_UP,
    )


def merge_evidences(
    flagged_points: list[tuple[int, float]],
    merge_gap_ms: int,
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
