from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_current_moderator,
    get_current_moderator_or_admin,
    get_moderation_service,
    get_storage_service,
)
from app.core.enums import (
    AppealStatus,
    ReportStatus,
    VideoViolationType,
    VideoVisibility,
)
from app.core.messages import ModerationMessage
from app.models.user import User
from app.schemas.moderation import (
    ModerationAIResultResponse,
    ModerationAppealListResponse,
    ModerationAppealResponse,
    ModerationAppealUpdateRequest,
    ModerationBulkReportUpdateResponse,
    ModerationCommentListResponse,
    ModerationCommentResponse,
    ModerationReportListResponse,
    ModerationReportResponse,
    ModerationReportUpdateRequest,
    ModerationReportedVideoItemResponse,
    ModerationReportedVideoListResponse,
    ModerationReviewCreateRequest,
    ModerationReviewListResponse,
    ModerationReviewResponse,
    ModerationTargetUserResponse,
    ModerationUserResponse,
    ModerationVideoInfoResponse,
    ModerationVideoListResponse,
    ModerationVideoReportItemResponse,
    ModerationVideoResponse,
    UserModerationActionResponse,
    UserModerationHistoryResponse,
    UserModerationSuspensionCreateRequest,
    UserModerationWarningCreateRequest,
)
from app.schemas.video import VideoMessageResponse
from app.api.v1.video_responses import get_video_response, get_video_responses
from app.services.moderation_services import ModerationService
from app.services.storage_services import StorageService
from app.services.thumbnail_services import get_thumbnail_download_urls


async def _sign_moderation_user_avatars(
    users: list[ModerationUserResponse | ModerationTargetUserResponse],
    moderation_service: ModerationService,
) -> None:
    avatar_urls = await moderation_service.get_avatar_download_urls(
        [user.avatar_url for user in users]
    )
    for user, avatar_url in zip(users, avatar_urls, strict=True):
        user.avatar_url = avatar_url


async def _sign_moderation_video_info_thumbnails(
    video_infos: list[ModerationVideoInfoResponse],
    thumbnail_paths: list[str | None],
    storage_service: StorageService,
) -> None:
    if not video_infos:
        return
    thumbnail_urls = await get_thumbnail_download_urls(
        storage_service=storage_service,
        thumbnail_paths=thumbnail_paths,
    )
    for info, thumbnail_url in zip(video_infos, thumbnail_urls, strict=True):
        info.thumbnail_url = thumbnail_url


router = APIRouter(
    prefix="/mod/videos",
    tags=["Moderation"],
)


@router.get(
    "",
    response_model=ModerationVideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy hàng đợi kiểm duyệt video",
)
async def get_moderation_videos(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    is_claimed: bool | None = None,
    owner_id: UUID | None = None,
    visibility: VideoVisibility | None = None,
) -> ModerationVideoListResponse:
    result = await moderation_service.list_videos(
        page=page,
        page_size=page_size,
        search=search,
        is_claimed=is_claimed,
        owner_id=owner_id,
        visibility=visibility,
    )
    response = ModerationVideoListResponse(
        items=await get_video_responses(
            result.items,
            ModerationVideoResponse,
            storage_service,
        ),
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for item in response.items
            for user in (item.owner, item.claimed_by)
            if user is not None
        ],
        moderation_service,
    )
    return response


@router.get(
    "/{video_id}",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin video dành cho kiểm duyệt",
)
async def get_moderation_video(
    video_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> ModerationVideoResponse:
    video = await moderation_service.get_video(video_id)
    response = await get_video_response(video, ModerationVideoResponse, storage_service)
    await _sign_moderation_user_avatars(
        [
            user
            for user in (response.owner, response.claimed_by)
            if user is not None
        ],
        moderation_service,
    )
    return response


@router.post(
    "/{video_id}/claim",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Nhận kiểm duyệt video",
)
async def claim_moderation_video(
    video_id: UUID,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> ModerationVideoResponse:
    video = await moderation_service.claim_video(
        video_id=video_id,
        moderator=current_moderator,
    )
    response = await get_video_response(video, ModerationVideoResponse, storage_service)
    await _sign_moderation_user_avatars(
        [
            user
            for user in (response.owner, response.claimed_by)
            if user is not None
        ],
        moderation_service,
    )
    return response


@router.post(
    "/{video_id}/release",
    response_model=ModerationVideoResponse,
    status_code=status.HTTP_200_OK,
    summary="Nhả video khỏi hàng đợi kiểm duyệt",
)
async def release_moderation_video(
    video_id: UUID,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> ModerationVideoResponse:
    video = await moderation_service.release_video(
        video_id=video_id,
        moderator=current_moderator,
    )
    response = await get_video_response(video, ModerationVideoResponse, storage_service)
    await _sign_moderation_user_avatars(
        [
            user
            for user in (response.owner, response.claimed_by)
            if user is not None
        ],
        moderation_service,
    )
    return response


@router.get(
    "/{video_id}/ai-moderations",
    response_model=list[ModerationAIResultResponse],
    status_code=status.HTTP_200_OK,
    summary="Lấy kết quả kiểm duyệt AI và bằng chứng theo mốc thời gian",
)
async def get_moderation_ai_results(
    video_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
) -> list[ModerationAIResultResponse]:
    results = await moderation_service.get_ai_moderations(video_id)
    return [ModerationAIResultResponse.model_validate(item) for item in results]


@router.get(
    "/{video_id}/moderation-reviews",
    response_model=ModerationReviewListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy lịch sử kiểm duyệt video",
)
async def get_moderation_reviews(
    video_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ModerationReviewListResponse:
    result = await moderation_service.get_review_history(
        video_id=video_id,
        page=page,
        page_size=page_size,
    )
    response = ModerationReviewListResponse(
        items=[
            ModerationReviewResponse.model_validate(review)
            for review in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_user_avatars(
        [
            review.moderator
            for review in response.items
            if review.moderator is not None
        ],
        moderation_service,
    )
    return response


@router.post(
    "/{video_id}/moderation-reviews",
    response_model=ModerationReviewResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duyệt hoặc từ chối video",
)
async def create_moderation_review(
    video_id: UUID,
    payload: ModerationReviewCreateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationReviewResponse:
    review = await moderation_service.create_review(
        video_id=video_id,
        moderator=current_moderator,
        payload=payload,
    )
    response = ModerationReviewResponse.model_validate(review)
    await _sign_moderation_user_avatars(
        [response.moderator] if response.moderator is not None else [],
        moderation_service,
    )
    return response


comment_moderation_router = APIRouter(
    prefix="/mod/comments",
    tags=["Comment Moderation"],
)


@comment_moderation_router.get(
    "",
    response_model=ModerationCommentListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách bình luận bị báo cáo",
)
async def get_moderation_comments(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=300)] = None,
    report_status: Annotated[
        ReportStatus,
        Query(alias="status"),
    ] = ReportStatus.OPEN,
    violation_type: VideoViolationType | None = None,
    video_id: UUID | None = None,
    author_id: UUID | None = None,
) -> ModerationCommentListResponse:
    result = await moderation_service.list_comments(
        page=page,
        page_size=page_size,
        search=search,
        report_status=report_status,
        violation_type=violation_type,
        video_id=video_id,
        author_id=author_id,
    )
    response = ModerationCommentListResponse(
        items=[
            ModerationCommentResponse.model_validate(comment)
            for comment in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for comment in response.items
            for user in (
                [comment.author]
                + [
                    report.reporter
                    for report in comment.reports
                    if report.reporter is not None
                ]
            )
        ],
        moderation_service,
    )
    return response


@comment_moderation_router.delete(
    "/{comment_id}",
    response_model=VideoMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Ẩn bình luận vi phạm",
)
async def delete_moderation_comment(
    comment_id: UUID,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> VideoMessageResponse:
    await moderation_service.delete_comment(
        comment_id=comment_id,
        moderator=current_moderator,
    )
    return VideoMessageResponse(message=ModerationMessage.COMMENT_HIDDEN.value)


report_moderation_router = APIRouter(
    prefix="/mod/reports",
    tags=["Report Management"],
)


@report_moderation_router.get(
    "",
    response_model=ModerationReportListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách báo cáo video",
)
async def get_moderation_reports(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    report_status: Annotated[
        ReportStatus,
        Query(alias="status"),
    ] = ReportStatus.OPEN,
    violation_type: VideoViolationType | None = None,
    video_id: UUID | None = None,
    reporter_id: UUID | None = None,
) -> ModerationReportListResponse:
    result = await moderation_service.list_reports(
        page=page,
        page_size=page_size,
        report_status=report_status,
        violation_type=violation_type,
        video_id=video_id,
        reporter_id=reporter_id,
    )
    response = ModerationReportListResponse(
        items=[
            ModerationReportResponse.model_validate(report)
            for report in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for report in response.items
            for user in (report.reporter, report.video.owner)
            if user is not None
        ],
        moderation_service,
    )
    return response


@report_moderation_router.get(
    "/videos",
    response_model=ModerationReportedVideoListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách báo cáo video gom nhóm theo video",
)
async def get_grouped_moderation_reports(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    report_status: Annotated[
        ReportStatus,
        Query(alias="status"),
    ] = ReportStatus.OPEN,
    violation_type: VideoViolationType | None = None,
) -> ModerationReportedVideoListResponse:
    result = await moderation_service.list_grouped_reports(
        page=page,
        page_size=page_size,
        report_status=report_status,
        violation_type=violation_type,
    )
    videos = [video for video, _ in result.items]
    video_responses = await get_video_responses(
        videos,
        ModerationVideoResponse,
        storage_service,
    )
    items = [
        ModerationReportedVideoItemResponse(
            video=video_response,
            report_count=len(reports),
            latest_reported_at=max(r.created_at for r in reports),
            reports=[
                ModerationVideoReportItemResponse.model_validate(report)
                for report in reports
            ],
        )
        for video_response, (_, reports) in zip(
            video_responses, result.items, strict=True
        )
    ]
    await _sign_moderation_user_avatars(
        [
            user
            for item in items
            for user in (
                [item.video.owner]
                + ([item.video.claimed_by] if item.video.claimed_by is not None else [])
                + [r.reporter for r in item.reports if r.reporter is not None]
            )
        ],
        moderation_service,
    )
    return ModerationReportedVideoListResponse(
        items=items,
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@report_moderation_router.patch(
    "/videos/{video_id}",
    response_model=ModerationBulkReportUpdateResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật hàng loạt báo cáo đang mở của một video",
)
async def update_grouped_moderation_reports(
    video_id: UUID,
    payload: ModerationReportUpdateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationBulkReportUpdateResponse:
    updated_count, video_status = (
        await moderation_service.update_video_reports_status(
            video_id=video_id,
            moderator=current_moderator,
            payload=payload,
        )
    )
    return ModerationBulkReportUpdateResponse(
        video_id=video_id,
        status=ReportStatus(payload.status.value),
        updated_count=updated_count,
        video_status=video_status,
    )


@report_moderation_router.get(
    "/{report_id}",
    response_model=ModerationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin báo cáo video",
)
async def get_moderation_report(
    report_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
) -> ModerationReportResponse:
    report = await moderation_service.get_report(report_id)
    response = ModerationReportResponse.model_validate(report)
    await _sign_moderation_user_avatars(
        [
            user
            for user in (response.reporter, response.video.owner)
            if user is not None
        ],
        moderation_service,
    )
    return response


@report_moderation_router.patch(
    "/{report_id}",
    response_model=ModerationReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật trạng thái báo cáo video",
)
async def update_moderation_report(
    report_id: UUID,
    payload: ModerationReportUpdateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> ModerationReportResponse:
    report = await moderation_service.update_report_status(
        report_id=report_id,
        moderator=current_moderator,
        payload=payload,
    )
    response = ModerationReportResponse.model_validate(report)
    await _sign_moderation_user_avatars(
        [
            user
            for user in (response.reporter, response.video.owner)
            if user is not None
        ],
        moderation_service,
    )
    return response


appeal_moderation_router = APIRouter(
    prefix="/mod/appeals",
    tags=["Appeal Management"],
)


@appeal_moderation_router.get(
    "",
    response_model=ModerationAppealListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách khiếu nại video",
)
async def get_moderation_appeals(
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    appeal_status: Annotated[
        AppealStatus,
        Query(alias="status"),
    ] = AppealStatus.OPEN,
    video_id: UUID | None = None,
    appellant_id: UUID | None = None,
    moderator_id: UUID | None = None,
) -> ModerationAppealListResponse:
    result = await moderation_service.list_appeals(
        page=page,
        page_size=page_size,
        appeal_status=appeal_status,
        video_id=video_id,
        appellant_id=appellant_id,
        moderator_id=moderator_id,
    )
    response = ModerationAppealListResponse(
        items=[
            ModerationAppealResponse.model_validate(appeal)
            for appeal in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_video_info_thumbnails(
        [appeal.video for appeal in response.items],
        [appeal.video.thumbnail_path for appeal in result.items],
        storage_service,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for appeal in response.items
            for user in (appeal.appellant, appeal.moderator, appeal.video.owner)
            if user is not None
        ],
        moderation_service,
    )
    return response


@appeal_moderation_router.get(
    "/{appeal_id}",
    response_model=ModerationAppealResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin khiếu nại video",
)
async def get_moderation_appeal(
    appeal_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> ModerationAppealResponse:
    appeal = await moderation_service.get_appeal(appeal_id)
    response = ModerationAppealResponse.model_validate(appeal)
    await _sign_moderation_video_info_thumbnails(
        [response.video],
        [appeal.video.thumbnail_path],
        storage_service,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for user in (
                response.appellant,
                response.moderator,
                response.video.owner,
            )
            if user is not None
        ],
        moderation_service,
    )
    return response


@appeal_moderation_router.patch(
    "/{appeal_id}",
    response_model=ModerationAppealResponse,
    status_code=status.HTTP_200_OK,
    summary="Quyết định khiếu nại video",
)
async def update_moderation_appeal(
    appeal_id: UUID,
    payload: ModerationAppealUpdateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
) -> ModerationAppealResponse:
    appeal = await moderation_service.update_appeal(
        appeal_id=appeal_id,
        moderator=current_moderator,
        payload=payload,
    )
    response = ModerationAppealResponse.model_validate(appeal)
    await _sign_moderation_video_info_thumbnails(
        [response.video],
        [appeal.video.thumbnail_path],
        storage_service,
    )
    await _sign_moderation_user_avatars(
        [
            user
            for user in (
                response.appellant,
                response.moderator,
                response.video.owner,
            )
            if user is not None
        ],
        moderation_service,
    )
    return response



user_moderation_router = APIRouter(
    prefix="/mod/users",
    tags=["User Enforcement"],
)


@user_moderation_router.get(
    "/{user_id}",
    response_model=UserModerationHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy lịch sử vi phạm của người dùng",
)
async def get_moderation_user_history(
    user_id: UUID,
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
    current_user: Annotated[User, Depends(get_current_moderator_or_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> UserModerationHistoryResponse:
    user, result = await moderation_service.get_user_moderation_history(
        user_id=user_id,
        page=page,
        page_size=page_size,
    )
    response = UserModerationHistoryResponse(
        user=ModerationTargetUserResponse.model_validate(user),
        items=[
            UserModerationActionResponse.model_validate(action)
            for action in result.items
        ],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )
    await _sign_moderation_user_avatars(
        [response.user]
        + [
            action.moderator
            for action in response.items
            if action.moderator is not None
        ],
        moderation_service,
    )
    return response


@user_moderation_router.post(
    "/{user_id}/warnings",
    response_model=UserModerationActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Gửi cảnh báo vi phạm cho người dùng",
)
async def create_user_warning(
    user_id: UUID,
    payload: UserModerationWarningCreateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> UserModerationActionResponse:
    action = await moderation_service.create_user_warning(
        user_id=user_id,
        moderator=current_moderator,
        payload=payload,
    )
    response = UserModerationActionResponse.model_validate(action)
    await _sign_moderation_user_avatars(
        [response.moderator] if response.moderator is not None else [],
        moderation_service,
    )
    return response


@user_moderation_router.post(
    "/{user_id}/suspend",
    response_model=UserModerationActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạm đình chỉ quyền đăng video và bình luận",
)
async def suspend_user(
    user_id: UUID,
    payload: UserModerationSuspensionCreateRequest,
    current_moderator: Annotated[User, Depends(get_current_moderator)],
    moderation_service: Annotated[
        ModerationService,
        Depends(get_moderation_service),
    ],
) -> UserModerationActionResponse:
    action = await moderation_service.suspend_user(
        user_id=user_id,
        moderator=current_moderator,
        payload=payload,
    )
    response = UserModerationActionResponse.model_validate(action)
    await _sign_moderation_user_avatars(
        [response.moderator] if response.moderator is not None else [],
        moderation_service,
    )
    return response
