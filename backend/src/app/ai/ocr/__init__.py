from typing import TYPE_CHECKING, Any

__all__ = [
    "OCRModerationEvidenceResult",
    "OCRModerationResult",
    "OCRVideoModerator",
]

if TYPE_CHECKING:
    from app.ai.ocr.main import OCRVideoModerator
    from app.ai.ocr.schemas import (
        OCRModerationEvidenceResult,
        OCRModerationResult,
    )


def __getattr__(name: str) -> Any:
    if name == "OCRVideoModerator":
        from app.ai.ocr.main import OCRVideoModerator

        return OCRVideoModerator
    if name in {"OCRModerationEvidenceResult", "OCRModerationResult"}:
        from app.ai.ocr import schemas

        return getattr(schemas, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
