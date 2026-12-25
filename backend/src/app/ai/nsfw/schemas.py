from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.core.enums import AIModerationCategory, AIModerationStatus


@dataclass(frozen=True, slots=True)
class NSFWModerationEvidenceResult:
    start_time_ms: int
    end_time_ms: int
    max_score: Decimal


@dataclass(frozen=True, slots=True)
class NSFWModerationResult:
    video_id: UUID
    category: AIModerationCategory
    status: AIModerationStatus
    max_score: Decimal
    review_threshold: Decimal
    block_threshold: Decimal
    model_version: str
    evidences: tuple[NSFWModerationEvidenceResult, ...]


@dataclass(frozen=True, slots=True)
class NSFWImageModerationResult:
    status: AIModerationStatus
    score: Decimal
    threshold: Decimal
    model_version: str
