from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import get_admin_service, get_current_admin
from app.core.enums import UserRole
from app.core.exceptions import PermissionDeniedException
from app.models.user import User
from app.schemas.admin import (
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserUpdateRequest,
)
from app.schemas.video import VideoMessageResponse
from app.services.admin_services import AdminService

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
)


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách người dùng",
)
async def get_admin_users(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
) -> AdminUserListResponse:
    result = await admin_service.list_users(
        page=page,
        page_size=page_size,
        search=search,
        role=role,
        is_active=is_active,
    )
    return AdminUserListResponse(
        items=[AdminUserResponse.model_validate(user) for user in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/users/{user_id}",
    response_model=AdminUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin người dùng",
)
async def get_admin_user(
    user_id: UUID,
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
) -> AdminUserResponse:
    user = await admin_service.get_user(user_id)
    if current_admin.role == UserRole.ADMIN and user.role == UserRole.SUPER_ADMIN:
        raise PermissionDeniedException()
    return AdminUserResponse.model_validate(user)


@router.patch(
    "/users/{user_id}",
    response_model=AdminUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật quyền và trạng thái người dùng",
)
async def update_admin_user(
    user_id: UUID,
    payload: AdminUserUpdateRequest,
    current_admin: Annotated[User, Depends(get_current_admin)],
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
) -> AdminUserResponse:
    user = await admin_service.update_user(
        user_id=user_id,
        actor=current_admin,
        payload=payload,
    )
    return AdminUserResponse.model_validate(user)


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Xóa mềm người dùng",
)
async def delete_admin_user(
    user_id: UUID,
    current_admin: Annotated[User, Depends(get_current_admin)],
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
) -> None:
    await admin_service.delete_user(user_id=user_id, actor=current_admin)


@router.delete(
    "/videos/{video_id}",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Xóa video vi phạm",
)
async def delete_admin_video(
    video_id: UUID,
    current_admin: Annotated[User, Depends(get_current_admin)],
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
) -> VideoMessageResponse:
    await admin_service.delete_video(video_id=video_id)
    return VideoMessageResponse(message="Xóa video thành công")
