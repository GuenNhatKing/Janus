from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status

from app.core.dependencies import (
    get_admin_service,
    get_current_admin,
    get_label_service,
)
from app.core.enums import (
    AuditAction,
    AuditTargetType,
    JobName,
    JobStatus,
    UserRole,
    WorkerStatus,
    WorkerType,
)
from app.core.messages import AdminMessage, VideoMessage
from app.models.user import User
from app.schemas.admin import (
    AdminAnalyticsResponse,
    AdminDashboardStatsResponse,
    AdminJobAIModerationResponse,
    AdminJobBulkRetryRequest,
    AdminJobBulkRetryResponse,
    AdminJobDetailResponse,
    AdminJobListResponse,
    AdminJobResponse,
    AdminJobRetryResponse,
    AdminJobVideoResponse,
    AdminUserActivityStatsResponse,
    AdminUserDetailsResponse,
    AdminUserListResponse,
    AdminUserModerationActionResponse,
    AdminUserResponse,
    AdminUserUpdateRequest,
    AdminWorkerListResponse,
    AuditLogListResponse,
    AuditLogResponse,
)
from app.schemas.label import LabelCreateRequest, LabelUpdateRequest
from app.schemas.video import LabelResponse, VideoMessageResponse
from app.services.admin_services import AdminService
from app.services.label_services import LabelService

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
)


async def _get_admin_user_responses(
    users: list[User],
    admin_service: AdminService,
) -> list[AdminUserResponse]:
    avatar_urls = await admin_service.get_avatar_download_urls(
        [user.avatar_url for user in users]
    )
    return [
        AdminUserResponse.model_validate(user).model_copy(
            update={"avatar_url": avatar_url}
        )
        for user, avatar_url in zip(users, avatar_urls, strict=True)
    ]


@router.get(
    "/dashboard/stats",
    response_model=AdminDashboardStatsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thống kê tổng quan và hiệu suất kiểm duyệt",
)
async def get_admin_dashboard_stats(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
) -> AdminDashboardStatsResponse:
    result = await admin_service.get_dashboard_stats()
    return AdminDashboardStatsResponse(**result)


@router.get(
    "/analytics",
    response_model=AdminAnalyticsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thống kê và phân tích hệ thống",
)
async def get_admin_analytics(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    period: Annotated[Literal["day", "week", "month", "year"], Query()] = "day",
) -> AdminAnalyticsResponse:
    result = await admin_service.get_analytics(period)
    return AdminAnalyticsResponse(**result)


@router.get(
    "/workers",
    response_model=AdminWorkerListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy danh sách và trạng thái kết nối của các worker",
)
async def get_admin_workers(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    worker_type: WorkerType | None = None,
    worker_status: WorkerStatus | None = Query(default=None, alias="status"),
) -> AdminWorkerListResponse:
    result = await admin_service.list_workers(
        worker_type=worker_type,
        status=worker_status,
    )
    return AdminWorkerListResponse(**result)


@router.get(
    "/audit-logs",
    response_model=AuditLogListResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy nhật ký thao tác của Moderator và Admin",
)
async def get_admin_audit_logs(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    actor_id: UUID | None = None,
    actor_role: UserRole | None = None,
    action: AuditAction | None = None,
    target_type: AuditTargetType | None = None,
    target_id: UUID | None = None,
    from_date: datetime | None = None,
    to_date: datetime | None = None,
) -> AuditLogListResponse:
    result = await admin_service.list_audit_logs(
        page=page,
        page_size=page_size,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        from_date=from_date,
        to_date=to_date,
    )
    return AuditLogListResponse(
        items=[AuditLogResponse.model_validate(item) for item in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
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
        actor=current_admin,
        page=page,
        page_size=page_size,
        search=search,
        role=role,
        is_active=is_active,
    )
    return AdminUserListResponse(
        items=await _get_admin_user_responses(result.items, admin_service),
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
    user = await admin_service.get_user(user_id=user_id, actor=current_admin)
    return (await _get_admin_user_responses([user], admin_service))[0]


@router.get(
    "/users/{user_id}/details",
    response_model=AdminUserDetailsResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy hồ sơ, hoạt động và lịch sử kiểm duyệt người dùng",
)
async def get_admin_user_details(
    user_id: UUID,
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> AdminUserDetailsResponse:
    user, activity, actions = await admin_service.get_user_details(
        user_id=user_id,
        actor=current_admin,
        page=page,
        page_size=page_size,
    )
    return AdminUserDetailsResponse(
        user=(await _get_admin_user_responses([user], admin_service))[0],
        activity=AdminUserActivityStatsResponse(**activity),
        moderation_actions=[
            AdminUserModerationActionResponse.model_validate(action).model_copy(
                update={
                    "moderator_username": (
                        action.moderator.username if action.moderator else None
                    )
                }
            )
            for action in actions.items
        ],
        moderation_actions_total=actions.total,
        page=actions.page,
        page_size=actions.page_size,
        total_pages=actions.total_pages,
    )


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
    return (await _get_admin_user_responses([user], admin_service))[0]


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
    await admin_service.delete_video(video_id=video_id, actor=current_admin)
    return VideoMessageResponse(message=VideoMessage.VIDEO_DELETED.value)


@router.get(
    "/jobs",
    response_model=AdminJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="Tìm kiếm và lấy danh sách video job",
)
async def get_admin_jobs(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    job_name: JobName | None = None,
    job_status: JobStatus | None = Query(default=None, alias="status"),
    video_id: UUID | None = None,
) -> AdminJobListResponse:
    result = await admin_service.list_jobs(
        page=page,
        page_size=page_size,
        job_name=job_name,
        status=job_status,
        video_id=video_id,
    )
    return AdminJobListResponse(
        items=[AdminJobResponse.model_validate(job) for job in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
        total_pages=result.total_pages,
    )


@router.post(
    "/jobs/retry-all",
    response_model=AdminJobBulkRetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Yêu cầu chạy lại hàng loạt video job thất bại",
)
async def retry_all_admin_jobs(
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
    payload: Annotated[AdminJobBulkRetryRequest | None, Body()] = None,
) -> AdminJobBulkRetryResponse:
    job_name = payload.job_name if payload is not None else None
    job_ids, retried_video_count = await admin_service.retry_failed_jobs(
        actor=current_admin,
        job_name=job_name,
    )
    retried_count = len(job_ids)
    message = (
        AdminMessage.JOBS_BULK_RETRY_SCHEDULED.value.format(count=retried_count)
        if retried_count > 0
        else AdminMessage.JOBS_BULK_RETRY_EMPTY.value
    )
    return AdminJobBulkRetryResponse(
        message=message,
        retried_count=retried_count,
        retried_video_count=retried_video_count,
        job_ids=job_ids,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=AdminJobDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Lấy thông tin chi tiết video job",
)
async def get_admin_job(
    job_id: UUID,
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
) -> AdminJobDetailResponse:
    job, moderation = await admin_service.get_job(job_id=job_id)
    return AdminJobDetailResponse(
        **AdminJobResponse.model_validate(job).model_dump(),
        video=AdminJobVideoResponse.model_validate(job.video),
        ai_moderation=(
            AdminJobAIModerationResponse.model_validate(moderation)
            if moderation is not None
            else None
        ),
    )


@router.post(
    "/jobs/{job_id}/retry",
    response_model=AdminJobRetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Yêu cầu chạy lại video job thất bại",
)
async def retry_admin_job(
    job_id: UUID,
    admin_service: Annotated[AdminService, Depends(get_admin_service)],
    current_admin: Annotated[User, Depends(get_current_admin)],
) -> AdminJobRetryResponse:
    job, event = await admin_service.retry_job(job_id=job_id, actor=current_admin)
    return AdminJobRetryResponse(
        message=AdminMessage.JOB_RETRY_SCHEDULED.value,
        job_id=job.id,
        status=job.status,
        outbox_event_id=event.id,
    )


@router.post(
    "/labels",
    response_model=LabelResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo nhãn",
)
async def create_admin_label(
    payload: LabelCreateRequest,
    current_admin: Annotated[User, Depends(get_current_admin)],
    label_service: Annotated[LabelService, Depends(get_label_service)],
) -> LabelResponse:
    label = await label_service.create_label(payload=payload, actor=current_admin)
    return LabelResponse.model_validate(label)


@router.patch(
    "/labels/{label_id}",
    response_model=LabelResponse,
    status_code=status.HTTP_200_OK,
    summary="Cập nhật nhãn",
)
async def update_admin_label(
    label_id: UUID,
    payload: LabelUpdateRequest,
    current_admin: Annotated[User, Depends(get_current_admin)],
    label_service: Annotated[LabelService, Depends(get_label_service)],
) -> LabelResponse:
    label = await label_service.update_label(
        label_id=label_id,
        payload=payload,
        actor=current_admin,
    )
    return LabelResponse.model_validate(label)


@router.delete(
    "/labels/{label_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Xóa nhãn",
)
async def delete_admin_label(
    label_id: UUID,
    current_admin: Annotated[User, Depends(get_current_admin)],
    label_service: Annotated[LabelService, Depends(get_label_service)],
) -> None:
    await label_service.delete_label(label_id=label_id, actor=current_admin)
