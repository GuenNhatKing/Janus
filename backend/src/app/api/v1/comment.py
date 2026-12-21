from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.messages import CommentMessage

from app.core.dependencies import (
    get_current_active_user,
    get_optional_current_active_user,
    get_video_service,
)
from app.models.user import User
from app.schemas.video import (
    VideoCommentListResponse,
    VideoCommentReportCreateRequest,
    VideoCommentReportResponse,
    VideoCommentResponse,
    VideoCommentUpdateRequest,
    VideoMessageResponse,
)
from app.services.video_services import VideoService

router = APIRouter(prefix="/comments", tags=["Comments"])


@router.get(
    "/{comment_id}/replies",
    response_model=VideoCommentListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách trả lời của bình luận",
)
async def get_comment_replies(
    comment_id: UUID,
    video_service: Annotated[VideoService, Depends(get_video_service)],
    current_user: Annotated[User | None, Depends(get_optional_current_active_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VideoCommentListResponse:
    result = await video_service.get_comment_replies(
        comment_id=comment_id,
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
    "/{comment_id}/reports",
    response_model=VideoCommentReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Báo cáo bình luận",
)
async def create_comment_report(
    comment_id: UUID,
    payload: VideoCommentReportCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoCommentReportResponse:
    report = await video_service.create_comment_report(
        comment_id=comment_id,
        reporter=current_user,
        payload=payload,
    )
    return VideoCommentReportResponse.model_validate(report)


@router.patch(
    "/{comment_id}",
    response_model=VideoCommentResponse,
    status_code=status.HTTP_200_OK,
    summary="Chỉnh sửa bình luận",
)
async def update_comment(
    comment_id: UUID,
    payload: VideoCommentUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoCommentResponse:
    comment = await video_service.update_video_comment(
        comment_id=comment_id,
        author=current_user,
        payload=payload,
    )
    return VideoCommentResponse.model_validate(comment)


@router.delete(
    "/{comment_id}",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Xóa bình luận",
)
async def delete_comment(
    comment_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.delete_video_comment(
        comment_id=comment_id,
        current_user=current_user,
    )
    return VideoMessageResponse(message=CommentMessage.COMMENT_DELETED.value)


@router.put(
    "/{comment_id}/like",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Thích bình luận",
)
async def like_comment(
    comment_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.like_video_comment(comment_id=comment_id, user=current_user)
    return VideoMessageResponse(message=CommentMessage.COMMENT_LIKED.value)


@router.delete(
    "/{comment_id}/like",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Bỏ thích bình luận",
)
async def unlike_comment(
    comment_id: UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    video_service: Annotated[VideoService, Depends(get_video_service)],
) -> VideoMessageResponse:
    await video_service.unlike_video_comment(comment_id=comment_id, user=current_user)
    return VideoMessageResponse(message=CommentMessage.COMMENT_UNLIKED.value)
