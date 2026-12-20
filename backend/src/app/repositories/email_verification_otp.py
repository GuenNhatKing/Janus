from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.email_verification_otp import EmailVerificationOTP
from app.repositories.base import BaseRepository


class EmailVerificationOTPRepository(BaseRepository[EmailVerificationOTP]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, EmailVerificationOTP)

    async def get_by_user_id_for_update(
        self,
        user_id: UUID,
    ) -> EmailVerificationOTP | None:
        stmt = (
            select(EmailVerificationOTP)
            .where(EmailVerificationOTP.user_id == user_id)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
