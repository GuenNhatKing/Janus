from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.core.enums import AIModerationCategory, AIModerationStatus


@dataclass(frozen=True, slots=True)
class ViolenceModerationEvidenceResult:
    start_time_ms: int
    end_time_ms: int
    max_score: Decimal


@dataclass(frozen=True, slots=True)
class ViolenceModerationResult:
    video_id: UUID
    category: AIModerationCategory
    status: AIModerationStatus
    max_score: Decimal
    review_threshold: Decimal
    block_threshold: Decimal
    model_version: str
    evidences: tuple[ViolenceModerationEvidenceResult, ...]
