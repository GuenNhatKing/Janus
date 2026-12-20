from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_active_user,
    get_optional_current_active_user,
    get_video_service,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.schemas.video import (
    ThumbnailUploadResponse,
    VideoCreateRequest,
    VideoListResponse,
    VideoMessageResponse,
    VideoResponse,
    VideoUpdateRequest,
    VideoUploadCompleteResponse,
    VideoUploadResponse,
)
from app.services.video_services import VideoService

router = APIRouter(
    prefix="/videos",
    tags=["Videos"],
)


@router.get(
    "/",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách video",
)
async def get_videos(
    video_service: Annotated[VideoService, Depends(get_video_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    status_filter: Annotated[VideoStatus | None, Query(alias="status")] = None,
    visibility_filter: Annotated[
        VideoVisibility | None, Query(alias="visibility")
    ] = None,
    owner_id: UUID | None = None,
) -> VideoListResponse:
    result = await video_service.list_videos(
        current_user=current_user,
        page=page,
        page_size=page_size,
        search=search,
        status=status_filter,
        visibility=visibility_filter,
        owner_id=owner_id,
    )
    return VideoListResponse(
        items=[VideoResponse.model_validate(video) for video in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.post(
    "/",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo video và lấy presigned URL để upload",
)
async def create_video(
    payload: VideoCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoUploadResponse:
    return await video_service.create_video(owner=current_user, payload=payload)


@router.post(
    "/{video_id}/complete-upload",
    response_model=VideoUploadCompleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Xác nhận upload video hoàn tất",
)
async def complete_video_upload(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoUploadCompleteResponse:
    return await video_service.complete_upload(
        video_id=video_id,
        owner_id=current_user.id,
    )


@router.post(
    "/{video_id}/thumbnail/upload-url",
    response_model=ThumbnailUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy presigned URL để upload thumbnail",
)
async def create_thumbnail_upload_url(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> ThumbnailUploadResponse:
    return await video_service.create_thumbnail_upload_url(
        video_id=video_id,
        owner_id=current_user.id,
    )


@router.get(
    "/{video_id}",
    response_model=VideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin chi tiết video",
)
async def get_video(
    video_id: UUID,
    video_service: Annotated[VideoService, Depends(get_video_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
) -> VideoResponse:
    video = await video_service.get_video(
        video_id=video_id,
        current_user=current_user,
    )
    return VideoResponse.model_validate(video)


@router.patch(
    "/{video_id}",
    response_model=VideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật thông tin video",
)
async def update_video(
    video_id: UUID,
    payload: VideoUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoResponse:
    video = await video_service.update_video(
        video_id=video_id,
        owner_id=current_user.id,
        payload=payload,
    )
    return VideoResponse.model_validate(video)


@router.delete(
    "/{video_id}",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Xóa video",
)
async def delete_video(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.delete_video(video_id=video_id, owner_id=current_user.id)
    return VideoMessageResponse(message="Xóa video thành công")
