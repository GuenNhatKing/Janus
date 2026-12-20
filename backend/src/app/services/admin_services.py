from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole
from app.core.exceptions import (
    PermissionDeniedException,
    StorageError,
    UserNotFoundException,
    VideoNotFoundException,
)
from app.core.messages import VideoMessage
from app.models.user import User
from app.repositories.base import Page
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.repositories.video import VideoRepository
from app.schemas.admin import AdminUserUpdateRequest
from app.services.storage_services import StorageService


class AdminService:
    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService,
    ) -> None:
        self.db = db
        self.storage_service = storage_service
        self.user_repo = UserRepository(db)
        self.video_repo = VideoRepository(db)
        self.refresh_token_family_repo = RefreshTokenFamilyRepository(db)

    async def list_users(
        self,
        actor: User,
        page: int,
        page_size: int,
        search: str | None,
        role: UserRole | None,
        is_active: bool | None,
    ) -> Page[User]:
        conditions = []

        if actor.role == UserRole.ADMIN:
            conditions.append(User.role != UserRole.SUPER_ADMIN)

        if role is not None:
            conditions.append(User.role == role)

        if is_active is not None:
            conditions.append(User.is_active.is_(is_active))

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    User.email.ilike(search_pattern),
                    User.username.ilike(search_pattern),
                    User.display_name.ilike(search_pattern),
                )
            )

        return await self.user_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[User.created_at.desc(), User.id.desc()],
            conditions=conditions,
        )

    async def get_user(self, user_id: UUID, actor: User) -> User:
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise UserNotFoundException()
        if actor.role == UserRole.ADMIN and user.role == UserRole.SUPER_ADMIN:
            raise PermissionDeniedException()
        return user

    async def update_user(
        self,
        user_id: UUID,
        actor: User,
        payload: AdminUserUpdateRequest,
    ) -> User:
        update_data = payload.model_dump(exclude_unset=True)
        user = await self.user_repo.get_by_id_for_update(user_id)
        if user is None:
            raise UserNotFoundException()

        if user.role == UserRole.SUPER_ADMIN:
            if actor.id != user.id or actor.role != UserRole.SUPER_ADMIN:
                raise PermissionDeniedException()
            if (
                update_data.get("role", UserRole.SUPER_ADMIN)
                != UserRole.SUPER_ADMIN
                or update_data.get("is_active", True) is False
            ):
                raise PermissionDeniedException()
        elif (
            actor.role == UserRole.ADMIN
            and user.role == UserRole.ADMIN
            and actor.id != user.id
        ):
            raise PermissionDeniedException()

        requested_role = update_data.get("role")
        if requested_role is not None:
            update_data["role"] = UserRole(requested_role.value)

        if not update_data:
            return user

        try:
            await self.user_repo.update(user, update_data)
            await self.db.commit()
            await self.db.refresh(user)
        except Exception:
            await self.db.rollback()
            raise

        return user

    async def delete_user(self, user_id: UUID, actor: User) -> None:
        user = await self.user_repo.get_by_id_for_update(user_id)
        if user is None or user.deleted_at is not None:
            raise UserNotFoundException()

        if user.role == UserRole.SUPER_ADMIN:
            raise PermissionDeniedException()

        if (
            actor.role == UserRole.ADMIN
            and user.role == UserRole.ADMIN
            and actor.id != user.id
        ):
            raise PermissionDeniedException()

        try:
            deleted_at = datetime.now(timezone.utc)
            user.deleted_at = deleted_at
            user.is_active = False
            user.token_version += 1
            await self.refresh_token_family_repo.revoke_all_by_user(
                user_id=user.id,
                revoked_at=deleted_at,
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def delete_video(self, video_id: UUID) -> None:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        prefixes = (f"raw/{video.id}/", f"hls/{video.id}/")
        object_keys: list[str] = []

        for prefix in prefixes:
            objects = await self.storage_service.list_files(prefix=prefix)
            object_keys.extend(item["key"] for item in objects)

        if object_keys:
            failed_keys = await self.storage_service.delete_files_batch(object_keys)
            if failed_keys:
                raise StorageError(VideoMessage.STORAGE_DELETE_FAILED.value)

        try:
            video.deleted_at = datetime.now(timezone.utc)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
