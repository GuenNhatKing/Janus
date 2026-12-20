from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_active_user,
    get_optional_current_active_user,
    get_user_service,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.schemas.auth import UserResponse
from app.schemas.user import UserListResponse, UserPublicResponse, UserUpdateRequest
from app.schemas.video import VideoListResponse, VideoResponse
from app.services.user_services import UserService

router = APIRouter(
    prefix="/users",
    tags=["Users"],
)


@router.get(
    "/",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách người dùng",
)
async def get_users(
    user_service: Annotated[UserService, Depends(get_user_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
) -> UserListResponse:
    result = await user_service.list_users(
        page=page,
        page_size=page_size,
        search=search,
    )
    return UserListResponse(
        items=[UserPublicResponse.model_validate(user) for user in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin tài khoản hiện tại",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    return current_user


@router.patch(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật thông tin tài khoản hiện tại",
)
async def update_me(
    payload: UserUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> User:
    return await user_service.update_me(user=current_user, payload=payload)


@router.get(
    "/{user_id}/videos",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách video của người dùng",
)
async def get_user_videos(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    status_filter: Annotated[VideoStatus | None, Query(alias="status")] = None,
    visibility_filter: Annotated[
        VideoVisibility | None, Query(alias="visibility")
    ] = None,
) -> VideoListResponse:
    result = await user_service.get_user_videos(
        user_id=user_id,
        current_user=current_user,
        page=page,
        page_size=page_size,
        search=search,
        status=status_filter,
        visibility=visibility_filter,
    )
    return VideoListResponse(
        items=[VideoResponse.model_validate(video) for video in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{user_id}",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin công khai của người dùng",
)
async def get_user(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> User:
    return await user_service.get_user(user_id)
