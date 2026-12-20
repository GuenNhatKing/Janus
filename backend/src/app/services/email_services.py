from typing import Protocol


class EmailServiceError(Exception):
    """Raised when an email provider cannot deliver a message."""


class EmailService(Protocol):
    async def send_verification_otp(self, recipient: str, otp: str) -> None:
        ...
