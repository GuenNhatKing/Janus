from typing import TYPE_CHECKING, Any

__all__ = [
    "AudioModerationEvidenceResult",
    "AudioModerationResult",
    "AudioVideoModerator",
]

if TYPE_CHECKING:
    from app.ai.audio.main import AudioVideoModerator
    from app.ai.audio.schemas import (
        AudioModerationEvidenceResult,
        AudioModerationResult,
    )


def __getattr__(name: str) -> Any:
    if name == "AudioVideoModerator":
        from app.ai.audio.main import AudioVideoModerator

        return AudioVideoModerator
    if name in {"AudioModerationEvidenceResult", "AudioModerationResult"}:
        from app.ai.audio import schemas

        return getattr(schemas, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
