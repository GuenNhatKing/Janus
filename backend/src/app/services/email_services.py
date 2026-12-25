from datetime import datetime, timezone
from email.message import EmailMessage

import aiosmtplib

from app.core.config import settings
from app.core.constants import VIETNAM_DATETIME_FORMAT, VIETNAM_TIMEZONE
from app.core.enums import UserModerationActionType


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

        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user,
            password=settings.smtp_password,
            use_tls=settings.smtp_port == 465,
            timeout=15,
        )

    async def send_user_moderation_action(
        self,
        recipient: str,
        display_name: str,
        action_type: UserModerationActionType,
        reason: str,
        expires_at: datetime | None,
    ) -> None:
        if action_type == UserModerationActionType.WARNING:
            subject = "Cảnh báo vi phạm - Janus"
            action_description = "Tài khoản của bạn đã nhận được cảnh báo vi phạm."
            expiration_message = ""
        elif action_type == UserModerationActionType.SUSPENSION:
            if expires_at is None:
                raise ValueError("Suspension email requires an expiration time")
            expiration = expires_at
            if expiration.tzinfo is None:
                expiration = expiration.replace(tzinfo=timezone.utc)
            expiration_text = expiration.astimezone(VIETNAM_TIMEZONE).strftime(
                VIETNAM_DATETIME_FORMAT
            )
            subject = "Thông báo đình chỉ quyền đăng bài - Janus"
            action_description = (
                "Tài khoản của bạn tạm thời không thể đăng video hoặc bình luận."
            )
            expiration_message = f"Thời gian đình chỉ kết thúc: {expiration_text}\n"
        else:
            raise ValueError("Unsupported user moderation email action")

        message = EmailMessage()
        message["From"] = settings.smtp_user
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(
            f"""Xin chào {display_name},

{action_description}

Lý do: {reason}
{expiration_message}
Nếu bạn cho rằng quyết định này chưa chính xác, vui lòng liên hệ đội ngũ Janus.

Janus
"""
        )
        await aiosmtplib.send(
            message,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user,
            password=settings.smtp_password,
            use_tls=settings.smtp_port == 465,
            timeout=15,
        )
