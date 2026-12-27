from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status

from app.core.dependencies import (
    get_current_active_user,
    get_optional_current_active_user,
    get_storage_service,
    get_user_service,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.schemas.auth import UserResponse
from app.schemas.user import (
    AvatarDownloadResponse,
    AvatarUploadCompleteRequest,
    AvatarUploadRequest,
    AvatarUploadResponse,
    UserFollowRequest,
    UserListResponse,
    UserPublicResponse,
    UserUpdateRequest,
)
from app.schemas.video import (
    VideoAppealListResponse,
    VideoAppealResponse,
    VideoListResponse,
    VideoReportListResponse,
    VideoReportResponse,
    VideoResponse,
)
from app.api.v1.video_responses import get_video_responses
from app.services.storage_services import StorageService
from app.services.user_services import UserService

router = APIRouter(
    prefix="/users",
    tags=["Users"],
)


async def _get_user_response(
    user: User,
    user_service: UserService,
) -> UserResponse:
    response = UserResponse.model_validate(user)
    response.avatar_url = await user_service.get_avatar_download_url(user.avatar_url)
    return response


async def _get_user_public_response(
    user: User,
    user_service: UserService,
    current_user: User | None = None,
) -> UserPublicResponse:
    response = UserPublicResponse.model_validate(user)
    response.avatar_url = await user_service.get_avatar_download_url(user.avatar_url)
    if current_user is not None and current_user.id != user.id:
        following_ids = await user_service.get_following_user_ids(
            current_user=current_user,
            target_user_ids=[user.id],
        )
        response.is_following = user.id in following_ids
    return response


async def _get_user_public_responses(
    users: list[User],
    user_service: UserService,
    current_user: User | None = None,
) -> list[UserPublicResponse]:
    avatar_urls = await user_service.get_avatar_download_urls(
        [user.avatar_url for user in users]
    )
    following_ids = await user_service.get_following_user_ids(
        current_user=current_user,
        target_user_ids=[user.id for user in users],
    )
    return [
        UserPublicResponse.model_validate(user).model_copy(
            update={
                "avatar_url": avatar_url,
                "is_following": user.id in following_ids,
            }
        )
        for user, avatar_url in zip(users, avatar_urls, strict=True)
    ]


@router.get(
    "/",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách người dùng",
)
async def get_users(
    user_service: Annotated[UserService, Depends(get_user_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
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
        items=await _get_user_public_responses(
            result.items, user_service, current_user
        ),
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
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserResponse:
    return await _get_user_response(current_user, user_service)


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
) -> UserResponse:
    user = await user_service.update_me(user=current_user, payload=payload)
    return await _get_user_response(user, user_service)


@router.post(
    "/me/avatar/upload-url",
    response_model=AvatarUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy presigned URL để tải avatar lên",
)
async def create_avatar_upload_url(
    payload: AvatarUploadRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> AvatarUploadResponse:
    return await user_service.create_avatar_upload_url(
        user=current_user,
        payload=payload,
    )


@router.post(
    "/me/avatar/complete-upload",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Xác nhận tải avatar hoàn tất",
)
async def complete_avatar_upload(
    payload: AvatarUploadCompleteRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserResponse:
    user = await user_service.complete_avatar_upload(
        user=current_user,
        mime_type=payload.mime_type,
    )
    return await _get_user_response(user, user_service)


@router.get(
    "/me/liked-videos",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách video đã thích",
)
async def get_my_liked_videos(
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoListResponse:
    result = await user_service.get_liked_videos(
        user=current_user,
        page=page,
        page_size=page_size,
    )
    return VideoListResponse(
        items=await get_video_responses(result.items, VideoResponse, storage_service),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/me/bookmarks",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách video đã lưu",
)
async def get_my_bookmarks(
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoListResponse:
    result = await user_service.get_bookmarked_videos(
        user=current_user,
        page=page,
        page_size=page_size,
    )
    return VideoListResponse(
        items=await get_video_responses(result.items, VideoResponse, storage_service),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/me/reports",
    response_model=VideoReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách báo cáo video của tôi",
)
async def get_my_reports(
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoReportListResponse:
    result = await user_service.get_my_reports(
        user=current_user,
        page=page,
        page_size=page_size,
    )
    return VideoReportListResponse(
        items=[VideoReportResponse.model_validate(report) for report in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/me/appeals",
    response_model=VideoAppealListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách khiếu nại video của tôi",
)
async def get_my_appeals(
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    video_id: Annotated[UUID | None, Query()] = None,
) -> VideoAppealListResponse:
    result = await user_service.get_my_appeals(
        user=current_user,
        page=page,
        page_size=page_size,
        video_id=video_id,
    )
    return VideoAppealListResponse(
        items=[VideoAppealResponse.model_validate(appeal) for appeal in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{user_id}/followings",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách người dùng đang được theo dõi",
)
async def get_user_followings(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
) -> UserListResponse:
    result = await user_service.get_user_followings(
        user_id=user_id,
        page=page,
        page_size=page_size,
        search=search,
    )
    return UserListResponse(
        items=await _get_user_public_responses(
            result.items, user_service, current_user
        ),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{user_id}/followers",
    response_model=UserListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách người dùng đang theo dõi",
)
async def get_user_followers(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
) -> UserListResponse:
    result = await user_service.get_user_followers(
        user_id=user_id,
        page=page,
        page_size=page_size,
        search=search,
    )
    return UserListResponse(
        items=await _get_user_public_responses(
            result.items, user_service, current_user
        ),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.put(
    "/{user_id}/follow",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Theo dõi người dùng",
)
async def follow_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
    payload: UserFollowRequest | None = Body(default=None),
) -> None:
    await user_service.follow_user(
        follower=current_user,
        following_id=user_id,
        source_video_id=payload.source_video_id if payload is not None else None,
    )


@router.delete(
    "/{user_id}/follow",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Bỏ theo dõi người dùng",
)
async def unfollow_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> None:
    await user_service.unfollow_user(follower=current_user, following_id=user_id)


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
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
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
        items=await get_video_responses(result.items, VideoResponse, storage_service),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.get(
    "/{user_id}/avatar/download-url",
    response_model=AvatarDownloadResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy URL tải avatar của người dùng",
)
async def get_user_avatar_download_url(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> AvatarDownloadResponse:
    return await user_service.get_avatar_download_response(user_id)


@router.get(
    "/{user_id}",
    response_model=UserPublicResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin công khai của người dùng",
)
async def get_user(
    user_id: UUID,
    user_service: Annotated[UserService, Depends(get_user_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
) -> UserPublicResponse:
    user = await user_service.get_user(user_id)
    return await _get_user_public_response(user, user_service, current_user)
