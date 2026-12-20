from email.message import EmailMessage

import aiosmtplib
from aiosmtplib.errors import SMTPException

from app.core.config import settings


class EmailServiceError(Exception):
    """Raised when an email provider cannot deliver a message."""


class EmailService:
    async def send_verification_otp(self, recipient: str, otp: str) -> None:
        message = EmailMessage()
        message["From"] = settings.smtp_user
        message["To"] = recipient
        message["Subject"] = "Xác thực địa chỉ email - Janus"
        message.set_content(
            f"""Xin chào,

Mã OTP để xác thực địa chỉ email cho tài khoản Janus của bạn là: {otp}

Mã có hiệu lực trong 10 phút. Không chia sẻ mã này với bất kỳ ai.

Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua email.

Janus
"""
        )

        try:
            await aiosmtplib.send(
                message,
                hostname=settings.smtp_host,
                port=settings.smtp_port,
                username=settings.smtp_user,
                password=settings.smtp_password,
                use_tls=settings.smtp_port == 465,
                timeout=15,
            )
        except (SMTPException, OSError, TimeoutError) as exc:
            raise EmailServiceError("SMTP email delivery failed") from exc
