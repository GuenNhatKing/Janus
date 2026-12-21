from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(slots=True)
class VerificationOTPJobPayload:
    event_id: UUID
    user_id: UUID
    recipient: str
    otp: str
    expires_at: datetime

    def __repr__(self) -> str:
        return (
            f"VerificationOTPJobPayload(event_id={self.event_id!r}, "
            f"user_id={self.user_id!r}, recipient={self.recipient!r}, "
            "otp='[REDACTED]')"
        )
