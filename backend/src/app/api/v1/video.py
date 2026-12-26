from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from app.core.dependencies import (
    get_current_active_user,
    get_optional_current_active_user,
    get_storage_service,
    get_video_feed_service,
    get_video_service,
)
from app.core.enums import ThumbnailMimeType, VideoStatus, VideoVisibility
from app.core.messages import VideoMessage
from app.models.user import User
from app.schemas.video import (
    ThumbnailUploadRequest,
    ThumbnailUploadResponse,
    VideoAIModerationResponse,
    VideoAppealCreateRequest,
    VideoAppealResponse,
    VideoCommentCreateRequest,
    VideoCommentListResponse,
    VideoCommentResponse,
    VideoCreateRequest,
    VideoLabelsResponse,
    VideoLabelsUpdateRequest,
    VideoListResponse,
    VideoMessageResponse,
    VideoPlaybackResponse,
    VideoReportCreateRequest,
    VideoReportResponse,
    VideoResponse,
    VideoUpdateRequest,
    VideoUploadCompleteResponse,
    VideoUploadResponse,
)
from app.schemas.video_tracking import (
    VideoFeedResponse,
    VideoViewCreateRequest,
    VideoViewResponse,
)
from app.api.v1.video_responses import get_video_response, get_video_responses
from app.services.storage_services import StorageService
from app.services.video_feed_services import VideoFeedService
from app.services.video_services import VideoService

router = APIRouter(
    prefix="/videos",
    tags=["Videos"],
)


@router.get(
    "/feed",
    response_model=VideoFeedResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy feed video cá nhân hóa",
)
async def get_video_feed(
    current_user: Annotated[User, Depends(get_current_active_user)],
    feed_service: Annotated[VideoFeedService, Depends(get_video_feed_service)],
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> VideoFeedResponse:
    return await feed_service.get_feed(user=current_user, limit=limit)


@router.get(
    "/",
    response_model=VideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách video",
)
async def get_videos(
    video_service: Annotated[VideoService, Depends(get_video_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    search_mode: Annotated[Literal["keyword", "hybrid"], Query()] = "keyword",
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
        search_mode=search_mode,
        status=status_filter,
        visibility=visibility_filter,
        owner_id=owner_id,
    )
    return VideoListResponse(
        items=await get_video_responses(result.items, VideoResponse, storage_service),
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
    "/{video_id}/upload-url",
    response_model=VideoUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Yêu cầu lại presigned URL để upload video",
)
async def renew_video_upload_url(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoUploadResponse:
    return await video_service.renew_upload_url(
        video_id=video_id,
        owner_id=current_user.id,
    )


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


@router.get(
    "/{video_id}/playback",
    response_model=VideoPlaybackResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy URL phát video",
)
async def create_video_playback(
    video_id: UUID,
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoPlaybackResponse:
    return await video_service.create_playback(
        video_id=video_id,
        current_user=current_user,
    )


@router.get(
    "/{video_id}/hls/{playlist_path:path}",
    status_code=status.HTTP_200_OK,
    summary="Lấy HLS playlist",
)
async def get_video_hls_playlist(
    video_id: UUID,
    playlist_path: str,
    video_service: Annotated[VideoService, Depends(get_video_service)],
    token: Annotated[str, Query(min_length=1)],
) -> Response:
    content = await video_service.get_hls_playlist(
        video_id=video_id,
        playlist_path=playlist_path,
        token=token,
    )
    return Response(
        content=content,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "private, no-store"},
    )


@router.post(
    "/{video_id}/view",
    response_model=VideoViewResponse,
    status_code=status.HTTP_200_OK,
    summary="Ghi nhận phiên xem video",
)
async def track_video_view(
    video_id: UUID,
    payload: VideoViewCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoViewResponse:
    accepted, qualified_view = await video_service.track_video_view(
        video_id=video_id,
        user=current_user,
        payload=payload,
    )
    return VideoViewResponse(
        accepted=accepted,
        qualified_view=qualified_view,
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
    payload: ThumbnailUploadRequest | None = None,
) -> ThumbnailUploadResponse:
    return await video_service.create_thumbnail_upload_url(
        video_id=video_id,
        owner_id=current_user.id,
        mime_type=(
            payload.mime_type if payload is not None else ThumbnailMimeType.JPEG
        ),
    )


@router.get(
    "/{video_id}/labels",
    response_model=VideoLabelsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách nhãn của video",
)
async def get_video_labels(
    video_id: UUID,
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoLabelsResponse:
    labels = await video_service.get_video_labels(
        video_id=video_id,
        current_user=current_user,
    )
    return VideoLabelsResponse(
        video_id=video_id,
        labels=labels,
    )


@router.put(
    "/{video_id}/labels",
    response_model=VideoLabelsResponse,
    status_code=status.HTTP_200_OK,
    summary="Thay thế danh sách nhãn của video",
)
async def update_video_labels(
    video_id: UUID,
    payload: VideoLabelsUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoLabelsResponse:
    labels = await video_service.update_video_labels(
        video_id=video_id,
        owner_id=current_user.id,
        label_ids=payload.label_ids,
    )
    return VideoLabelsResponse(
        video_id=video_id,
        labels=labels,
    )


@router.put(
    "/{video_id}/like",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Thích video",
)
async def like_video(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.like_video(video_id=video_id, user=current_user)
    return VideoMessageResponse(message=VideoMessage.VIDEO_LIKED.value)


@router.delete(
    "/{video_id}/like",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Bỏ thích video",
)
async def unlike_video(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.unlike_video(video_id=video_id, user=current_user)
    return VideoMessageResponse(message=VideoMessage.VIDEO_UNLIKED.value)


@router.put(
    "/{video_id}/bookmark",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Lưu video",
)
async def bookmark_video(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.bookmark_video(video_id=video_id, user=current_user)
    return VideoMessageResponse(message=VideoMessage.VIDEO_BOOKMARKED.value)


@router.delete(
    "/{video_id}/bookmark",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Bỏ lưu video",
)
async def unbookmark_video(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.unbookmark_video(video_id=video_id, user=current_user)
    return VideoMessageResponse(message=VideoMessage.VIDEO_UNBOOKMARKED.value)


@router.post(
    "/{video_id}/reports",
    response_model=VideoReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Báo cáo video",
)
async def create_video_report(
    video_id: UUID,
    payload: VideoReportCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoReportResponse:
    report = await video_service.create_video_report(
        video_id=video_id,
        reporter=current_user,
        payload=payload,
    )
    return VideoReportResponse.model_validate(report)


@router.post(
    "/{video_id}/appeals",
    response_model=VideoAppealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Gửi khiếu nại video",
)
async def create_video_appeal(
    video_id: UUID,
    payload: VideoAppealCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoAppealResponse:
    appeal = await video_service.create_video_appeal(
        video_id=video_id,
        owner_id=current_user.id,
        payload=payload,
    )
    return VideoAppealResponse.model_validate(appeal)


@router.get(
    "/{video_id}/comments",
    response_model=VideoCommentListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách bình luận gốc của video",
)
async def get_video_comments(
    video_id: UUID,
    video_service: Annotated[VideoService, Depends(get_video_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoCommentListResponse:
    result = await video_service.get_video_comments(
        video_id=video_id,
        current_user=current_user,
        page=page,
        page_size=page_size,
    )
    return VideoCommentListResponse(
        items=[VideoCommentResponse.model_validate(item) for item in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.post(
    "/{video_id}/comments",
    response_model=VideoCommentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo bình luận hoặc trả lời bình luận",
)
async def create_video_comment(
    video_id: UUID,
    payload: VideoCommentCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoCommentResponse:
    comment = await video_service.create_video_comment(
        video_id=video_id,
        author=current_user,
        payload=payload,
    )
    return VideoCommentResponse.model_validate(comment)


@router.get(
    "/{video_id}/ai-moderations",
    response_model=list[VideoAIModerationResponse],
    status_code=status.HTTP_200_OK,
    summary="Lấy kết quả kiểm duyệt AI của video",
)
async def get_video_ai_moderations(
    video_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> list[VideoAIModerationResponse]:
    results = await video_service.get_ai_moderations(
        video_id=video_id,
        owner_id=current_user.id,
    )
    return [VideoAIModerationResponse.model_validate(item) for item in results]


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
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> VideoResponse:
    video = await video_service.get_video(
        video_id=video_id,
        current_user=current_user,
    )
    return await get_video_response(video, VideoResponse, storage_service)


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
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> VideoResponse:
    video = await video_service.update_video(
        video_id=video_id,
        owner_id=current_user.id,
        payload=payload,
    )
    return await get_video_response(video, VideoResponse, storage_service)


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
    return VideoMessageResponse(message=VideoMessage.VIDEO_DELETED.value)
