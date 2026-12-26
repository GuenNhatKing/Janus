from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from helpers import (
    ADMIN_JOB_PREFIX,
    ADMIN_PREFIX,
    AUTH_PREFIX,
    COMMENT_PREFIX,
    MOD_APPEAL_PREFIX,
    MOD_COMMENT_PREFIX,
    MOD_REPORT_PREFIX,
    MOD_USER_PREFIX,
    MOD_VIDEO_PREFIX,
    USER_PREFIX,
    VIDEO_PREFIX,
    create_video,
    login_user,
    make_user_data,
    register_and_login,
    register_user,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    AppealStatus,
    JobName,
    JobStatus,
    ModerationStatus,
    ReportStatus,
    UserRole,
    VideoStatus,
    VideoViolationType,
)
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.moderation_review import ModerationReview
from app.models.video import Video
from app.models.video_job import VideoJob
from app.schemas.admin import (
    AdminDashboardStatsResponse,
    AdminJobBulkRetryResponse,
    AdminJobDetailResponse,
    AdminJobListResponse,
    AdminUserResponse,
    AdminWorkerListResponse,
    AuditLogListResponse,
    AuditLogResponse,
    ModeratorActivityStatsResponse,
)
from app.schemas.auth import TokenResponse, UserResponse
from app.schemas.moderation import (
    ModerationAppealResponse,
    ModerationBulkReportUpdateResponse,
    ModerationCommentResponse,
    ModerationReportResponse,
    ModerationReportedVideoItemResponse,
    ModerationVideoReportItemResponse,
    ModerationVideoResponse,
    UserModerationHistoryResponse,
)
from app.schemas.user import UserListResponse, UserPublicResponse
from app.schemas.video import (
    ThumbnailUploadResponse,
    VideoAIEvidenceResponse,
    VideoAIModerationResponse,
    VideoCommentResponse,
    VideoListResponse,
    VideoPlaybackResponse,
    VideoResponse,
    VideoUploadCompleteResponse,
    VideoUploadResponse,
)
from app.schemas.video_tracking import (
    VideoFeedItemResponse,
    VideoFeedOwnerResponse,
    VideoFeedResponse,
    VideoViewResponse,
)

PAGINATION_KEYS = {"items", "total", "page", "page_size", "total_pages"}

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
OTHER_DATA = make_user_data("otheruser", "other@example.com", "Other User")
MOD_1_DATA = make_user_data("modone", "mod1@example.com", "Mod One")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")


def assert_app_error(body: dict) -> None:
    assert set(body.keys()) == {"detail"}
    assert isinstance(body["detail"], str)
    assert body["detail"] != ""


def assert_validation_error(body: dict) -> None:
    assert set(body.keys()) == {"detail"}
    assert isinstance(body["detail"], list)
    assert len(body["detail"]) >= 1
    for item in body["detail"]:
        assert set(item.keys()) == {"loc", "msg", "type"}
        assert isinstance(item["loc"], list)
        assert isinstance(item["msg"], str)
        assert isinstance(item["type"], str)


@pytest.mark.asyncio
async def test_health_and_openapi_schema_contract(client: AsyncClient):
    res_health = await client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json() == {"status": "ok"}

    res_openapi = await client.get("/openapi.json")
    assert res_openapi.status_code == 200
    spec = res_openapi.json()
    assert "paths" in spec
    assert "components" in spec
    assert len(spec["paths"]) >= 45

    total_operations = sum(
        1
        for path_item in spec["paths"].values()
        for method in path_item
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    )
    assert total_operations == 96


@pytest.mark.asyncio
async def test_error_response_contracts(
    client: AsyncClient, db_session: AsyncSession
):
    # 401 - chưa đăng nhập
    res_401 = await client.get(f"{USER_PREFIX}/me")
    assert res_401.status_code == 401
    assert_app_error(res_401.json())

    # 422 - lỗi validation
    res_422 = await register_user(client, {**OWNER_DATA, "email": "invalid"})
    assert res_422.status_code == 422
    assert_validation_error(res_422.json())

    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_DATA)

    # 400 - lỗi nghiệp vụ (tự follow chính mình)
    res_400 = await client.post(
        f"{AUTH_PREFIX}/change-password",
        json={"old_password": "WrongPassword1!", "new_password": "NewPassword123!"},
        headers=owner_headers,
    )
    assert res_400.status_code == 400
    assert_app_error(res_400.json())

    # 404 - không tồn tại
    res_404 = await client.get(f"{VIDEO_PREFIX}/{uuid4()}", headers=owner_headers)
    assert res_404.status_code == 404
    assert_app_error(res_404.json())

    # 403 - không có quyền
    res_403 = await client.get(f"{ADMIN_PREFIX}/users", headers=owner_headers)
    assert res_403.status_code == 403
    assert_app_error(res_403.json())

    # 409 - trùng lặp
    res_409 = await register_user(client, OWNER_DATA)
    assert res_409.status_code == 409
    assert_app_error(res_409.json())

    # 429 - resend OTP cooldown kèm Retry-After
    unverified_data = make_user_data("cooldownu", "cooldown@example.com", "Cool Down")
    assert (await register_user(client, unverified_data)).status_code == 201
    res_429 = await client.post(
        f"{AUTH_PREFIX}/email-verification/request",
        json={"email": unverified_data["email"]},
    )
    assert res_429.status_code == 429
    assert_app_error(res_429.json())
    assert "retry-after" in res_429.headers

    assert other_headers is not None


@pytest.mark.asyncio
async def test_core_dto_response_contracts(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_1_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    # TokenResponse
    login_body = (
        await login_user(client, OWNER_DATA["username"], OWNER_DATA["password"])
    ).json()
    assert set(login_body.keys()) == set(TokenResponse.model_fields.keys())

    # UserResponse & UserPublicResponse & UserListResponse
    me_body = (await client.get(f"{USER_PREFIX}/me", headers=owner_headers)).json()
    assert set(me_body.keys()) == set(UserResponse.model_fields.keys())
    users_body = (await client.get(f"{USER_PREFIX}/")).json()
    assert set(users_body.keys()) == set(UserListResponse.model_fields.keys())
    assert set(users_body.keys()) == PAGINATION_KEYS
    assert set(users_body["items"][0].keys()) == set(
        UserPublicResponse.model_fields.keys()
    )

    # VideoUploadResponse & VideoUploadCompleteResponse
    upload_body = (await create_video(client, owner_headers)).json()
    assert set(upload_body.keys()) == set(VideoUploadResponse.model_fields.keys())
    video_id = upload_body["video_id"]
    fake_storage.files.add(upload_body["storage_path"])
    complete_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=owner_headers
        )
    ).json()
    assert set(complete_body.keys()) == set(
        VideoUploadCompleteResponse.model_fields.keys()
    )

    # Publish video với HLS để check Thumbnail, Playback, VideoResponse, Comment
    video = await db_session.get(Video, UUID(video_id))
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    video.hls_master_path = f"hls/{video_id}/master.m3u8"
    video.video_duration_ms = 10_000
    await db_session.commit()

    thumb_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=owner_headers
        )
    ).json()
    assert set(thumb_body.keys()) == set(ThumbnailUploadResponse.model_fields.keys())

    pb_body = (await client.get(f"{VIDEO_PREFIX}/{video_id}/playback")).json()
    assert set(pb_body.keys()) == set(VideoPlaybackResponse.model_fields.keys())

    video_list = (await client.get(f"{VIDEO_PREFIX}/")).json()
    assert set(video_list.keys()) == set(VideoListResponse.model_fields.keys())
    assert set(video_list["items"][0].keys()) == set(VideoResponse.model_fields.keys())

    ai_mod = AIModeration(
        video_id=UUID(video_id),
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.REVIEW,
        max_score=Decimal("0.7200"),
        review_threshold=Decimal("0.6000"),
        block_threshold=Decimal("0.9800"),
        model_version="resnet50_nsfw_v1",
    )
    db_session.add(ai_mod)
    await db_session.flush()
    db_session.add(
        AIModerationEvidence(
            ai_moderation_id=ai_mod.id,
            start_time_ms=1000,
            end_time_ms=3000,
            max_score=Decimal("0.7200"),
        )
    )
    await db_session.commit()
    ai_mod_body = (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/ai-moderations", headers=owner_headers
        )
    ).json()
    assert len(ai_mod_body) == 1
    assert set(ai_mod_body[0].keys()) == set(
        VideoAIModerationResponse.model_fields.keys()
    )
    assert set(ai_mod_body[0]["evidences"][0].keys()) == set(
        VideoAIEvidenceResponse.model_fields.keys()
    )

    view_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={
                "event_id": str(uuid4()),
                "watch_time": 5_000,
                "replay_count": 0,
            },
            headers=other_headers,
        )
    ).json()
    assert set(view_body.keys()) == set(VideoViewResponse.model_fields.keys())

    feed_body = (
        await client.get(f"{VIDEO_PREFIX}/feed", headers=other_headers)
    ).json()
    assert set(feed_body.keys()) == set(VideoFeedResponse.model_fields.keys())
    if feed_body["items"]:
        assert set(feed_body["items"][0].keys()) == set(
            VideoFeedItemResponse.model_fields.keys()
        )
        assert set(feed_body["items"][0]["owner"].keys()) == set(
            VideoFeedOwnerResponse.model_fields.keys()
        )

    comment_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Contract comment"},
            headers=other_headers,
        )
    ).json()
    assert set(comment_body.keys()) == set(VideoCommentResponse.model_fields.keys())

    # Reports & Comment Reports
    report_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json={"violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value},
            headers=other_headers,
        )
    ).json()
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_body['id']}/reports",
            json={
                "violation_type": VideoViolationType.HARASSMENT_OR_DEFAMATION.value
            },
            headers=owner_headers,
        )
    ).status_code == 201

    mod_reports = (
        await client.get(MOD_REPORT_PREFIX, headers=mod_headers)
    ).json()
    assert set(mod_reports["items"][0].keys()) == set(
        ModerationReportResponse.model_fields.keys()
    )
    assert mod_reports["items"][0]["status"] == ReportStatus.OPEN.value
    assert mod_reports["items"][0]["id"] == report_body["id"]

    mod_grouped_reports = (
        await client.get(f"{MOD_REPORT_PREFIX}/videos", headers=mod_headers)
    ).json()
    assert set(mod_grouped_reports.keys()) == PAGINATION_KEYS
    assert set(mod_grouped_reports["items"][0].keys()) == set(
        ModerationReportedVideoItemResponse.model_fields.keys()
    )
    assert set(mod_grouped_reports["items"][0]["reports"][0].keys()) == set(
        ModerationVideoReportItemResponse.model_fields.keys()
    )
    assert set(ModerationBulkReportUpdateResponse.model_fields.keys()) == {
        "video_id",
        "status",
        "updated_count",
        "video_status",
    }

    mod_comments = (
        await client.get(MOD_COMMENT_PREFIX, headers=mod_headers)
    ).json()
    assert set(mod_comments["items"][0].keys()) == set(
        ModerationCommentResponse.model_fields.keys()
    )

    # Moderation Video & Appeal
    rej_id = UUID((await create_video(client, owner_headers)).json()["video_id"])
    rej_video = await db_session.get(Video, rej_id)
    rej_video.status = VideoStatus.REJECTED
    db_session.add(
        ModerationReview(
            video_id=rej_id,
            moderator_id=UUID(mod_id),
            status=ModerationStatus.REJECT,
            reject_reason="Test",
        )
    )
    await db_session.commit()

    appeal_body = (
        await client.post(
            f"{VIDEO_PREFIX}/{rej_id}/appeals",
            json={"detail": "Appeal detail"},
            headers=owner_headers,
        )
    ).json()
    assert appeal_body["status"] == AppealStatus.OPEN.value
    mod_appeals = (await client.get(MOD_APPEAL_PREFIX, headers=mod_headers)).json()
    assert set(mod_appeals["items"][0].keys()) == set(
        ModerationAppealResponse.model_fields.keys()
    )

    pend_id = UUID((await create_video(client, owner_headers)).json()["video_id"])
    pend_video = await db_session.get(Video, pend_id)
    pend_video.status = VideoStatus.PENDING_REVIEW
    await db_session.commit()
    mod_video = (
        await client.get(f"{MOD_VIDEO_PREFIX}/{pend_id}", headers=mod_headers)
    ).json()
    assert set(mod_video.keys()) == set(ModerationVideoResponse.model_fields.keys())

    # UserModerationHistoryResponse
    mod_hist = (
        await client.get(f"{MOD_USER_PREFIX}/{owner_id}", headers=mod_headers)
    ).json()
    assert set(mod_hist.keys()) == set(
        UserModerationHistoryResponse.model_fields.keys()
    )

    # Admin Users, Jobs, Dashboard Stats, Audit Logs
    admin_user = (
        await client.get(f"{ADMIN_PREFIX}/users/{owner_id}", headers=admin_headers)
    ).json()
    assert set(admin_user.keys()) == set(AdminUserResponse.model_fields.keys())

    job = VideoJob(
        video_id=UUID(video_id),
        job_name=JobName.TRANSCODING,
        status=JobStatus.FAILED,
        error_message="err",
    )
    db_session.add(job)
    await db_session.commit()
    job_list = (await client.get(ADMIN_JOB_PREFIX, headers=admin_headers)).json()
    assert set(job_list.keys()) == set(AdminJobListResponse.model_fields.keys())
    job_detail = (
        await client.get(f"{ADMIN_JOB_PREFIX}/{job.id}", headers=admin_headers)
    ).json()
    assert set(job_detail.keys()) == set(AdminJobDetailResponse.model_fields.keys())
    bulk_retry = (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/retry-all",
            json={"job_name": JobName.TRANSCODING.value},
            headers=admin_headers,
        )
    ).json()
    assert set(bulk_retry.keys()) == set(
        AdminJobBulkRetryResponse.model_fields.keys()
    )

    stats = (
        await client.get(f"{ADMIN_PREFIX}/dashboard/stats", headers=admin_headers)
    ).json()
    assert set(stats.keys()) == set(AdminDashboardStatsResponse.model_fields.keys())
    if stats["moderators"]:
        assert set(stats["moderators"][0].keys()) == set(
            ModeratorActivityStatsResponse.model_fields.keys()
        )

    workers = (
        await client.get(f"{ADMIN_PREFIX}/workers", headers=admin_headers)
    ).json()
    assert set(workers.keys()) == set(AdminWorkerListResponse.model_fields.keys())

    audit = (
        await client.get(f"{ADMIN_PREFIX}/audit-logs", headers=admin_headers)
    ).json()
    assert set(audit.keys()) == set(AuditLogListResponse.model_fields.keys())
    if audit["items"]:
        assert set(audit["items"][0].keys()) == set(
            AuditLogResponse.model_fields.keys()
        )
