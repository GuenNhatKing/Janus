from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from helpers import (
    ADMIN_JOB_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import MODEL_VERSION as NSFW_MODEL_VERSION
from app.ai.nsfw.constants import NSFW_MODERATION_TASK
from app.ai.violence.constants import MODEL_VERSION as VIOLENCE_MODEL_VERSION
from app.ai.violence.constants import VIOLENCE_MODERATION_TASK
from app.core.constants import VIDEO_PROCESSING_TASK
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    OutboxEventStatus,
    UserRole,
    VideoStatus,
)
from app.models.ai_moderation import AIModeration
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video
from app.models.video_job import VideoJob

ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
USER_DATA = make_user_data("normaluser", "normal@example.com", "Normal User")


async def set_user_role(db_session: AsyncSession, user_id: str, role: UserRole) -> User:
    user = await db_session.get(User, UUID(user_id))
    user.role = role
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_admin_jobs_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    fake_id = uuid4()

    # Chưa đăng nhập -> 401
    assert (await client.get(ADMIN_JOB_PREFIX)).status_code == 401
    assert (await client.get(f"{ADMIN_JOB_PREFIX}/{fake_id}")).status_code == 401
    assert (
        await client.post(f"{ADMIN_JOB_PREFIX}/{fake_id}/retry")
    ).status_code == 401

    # USER và MODERATOR không có quyền admin -> 403
    for headers in (user_headers, mod_headers):
        assert (
            await client.get(ADMIN_JOB_PREFIX, headers=headers)
        ).status_code == 403
        assert (
            await client.get(f"{ADMIN_JOB_PREFIX}/{fake_id}", headers=headers)
        ).status_code == 403
        assert (
            await client.post(f"{ADMIN_JOB_PREFIX}/{fake_id}/retry", headers=headers)
        ).status_code == 403

    # ADMIN và SUPER_ADMIN được truy cập -> 200
    for headers in (admin_headers, super_headers):
        assert (
            await client.get(ADMIN_JOB_PREFIX, headers=headers)
        ).status_code == 200


@pytest.mark.asyncio
async def test_list_and_get_admin_jobs(client: AsyncClient, db_session: AsyncSession):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    owner_headers, owner_id = await register_and_login(client, db_session, USER_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    # create_video_id tự tạo sẵn 1 job UPLOADING cho mỗi video
    vid_1 = await create_video_id(client, owner_headers, caption="Video 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Video 2")

    transcode_job = VideoJob(
        video_id=vid_1,
        job_name=JobName.TRANSCODING,
        status=JobStatus.FAILED,
        error_message="ffmpeg error",
    )
    nsfw_job = VideoJob(
        video_id=vid_2,
        job_name=JobName.NSFW_MODERATING,
        status=JobStatus.SUCCEEDED,
    )
    nsfw_mod = AIModeration(
        video_id=vid_2,
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.ALLOW,
        model_version=NSFW_MODEL_VERSION,
        review_threshold=Decimal("0.50"),
        block_threshold=Decimal("0.85"),
        max_score=Decimal("0.12"),
    )
    db_session.add_all([transcode_job, nsfw_job, nsfw_mod])
    await db_session.commit()

    # Tổng cộng 4 job (2 UPLOADING + 1 TRANSCODING + 1 NSFW_MODERATING)
    res_all = await client.get(ADMIN_JOB_PREFIX, headers=admin_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 4

    # Filter theo job_name, status, video_id
    res_filter = await client.get(
        ADMIN_JOB_PREFIX,
        params={
            "job_name": JobName.TRANSCODING.value,
            "status": JobStatus.FAILED.value,
            "video_id": str(vid_1),
        },
        headers=admin_headers,
    )
    assert res_filter.status_code == 200
    assert [j["id"] for j in res_filter.json()["items"]] == [str(transcode_job.id)]

    # Phân trang & validation query params
    res_page = await client.get(
        ADMIN_JOB_PREFIX,
        params={"page": 1, "page_size": 2},
        headers=admin_headers,
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 4
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 2

    assert (
        await client.get(
            ADMIN_JOB_PREFIX, params={"page": 0}, headers=admin_headers
        )
    ).status_code == 422
    assert (
        await client.get(
            ADMIN_JOB_PREFIX, params={"page_size": 101}, headers=admin_headers
        )
    ).status_code == 422

    # Chi tiết job không tồn tại -> 404
    assert (
        await client.get(f"{ADMIN_JOB_PREFIX}/{uuid4()}", headers=admin_headers)
    ).status_code == 404

    # Chi tiết TRANSCODING job -> ai_moderation là None
    res_tc = await client.get(
        f"{ADMIN_JOB_PREFIX}/{transcode_job.id}", headers=admin_headers
    )
    assert res_tc.status_code == 200
    tc_body = res_tc.json()
    assert tc_body["id"] == str(transcode_job.id)
    assert tc_body["video"]["id"] == str(vid_1)
    assert tc_body["video"]["owner_id"] == owner_id
    assert tc_body["ai_moderation"] is None

    # Chi tiết NSFW_MODERATING job -> có kèm ai_moderation
    res_nsfw = await client.get(
        f"{ADMIN_JOB_PREFIX}/{nsfw_job.id}", headers=admin_headers
    )
    assert res_nsfw.status_code == 200
    nsfw_body = res_nsfw.json()
    assert nsfw_body["ai_moderation"] is not None
    assert nsfw_body["ai_moderation"]["category"] == AIModerationCategory.NSFW.value
    assert nsfw_body["ai_moderation"]["model_version"] == NSFW_MODEL_VERSION


@pytest.mark.asyncio
async def test_retry_admin_job_transcoding(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    owner_headers, _ = await register_and_login(client, db_session, USER_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    video_id = await create_video_id(client, owner_headers, caption="Retry Video")
    video = await db_session.get(Video, video_id)

    # Job không tồn tại -> 404
    assert (
        await client.post(f"{ADMIN_JOB_PREFIX}/{uuid4()}/retry", headers=admin_headers)
    ).status_code == 404

    # Job UPLOADING kể cả FAILED -> không được retry (409)
    upload_job = (
        await db_session.execute(
            select(VideoJob).where(
                VideoJob.video_id == video_id,
                VideoJob.job_name == JobName.UPLOADING,
            )
        )
    ).scalar_one()
    upload_job.status = JobStatus.FAILED
    upload_job_id = upload_job.id
    await db_session.commit()
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{upload_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Job TRANSCODING chưa FAILED -> 409
    now = datetime.now(timezone.utc)
    tc_job = VideoJob(
        video_id=video_id,
        job_name=JobName.TRANSCODING,
        status=JobStatus.RUNNING,
        error_message="boom",
        started_at=now,
        completed_at=now,
    )
    db_session.add(tc_job)
    await db_session.commit()
    tc_job_id = tc_job.id
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{tc_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Job FAILED nhưng video không ở trạng thái FAILED -> 409
    tc_job.status = JobStatus.FAILED
    await db_session.commit()
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{tc_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Video bị soft-delete -> 409
    video.status = VideoStatus.FAILED
    video.deleted_at = now
    await db_session.commit()
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{tc_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Điều kiện hợp lệ -> 202, reset job, đổi video sang TRANSCODING và tạo OutboxEvent
    video.deleted_at = None
    await db_session.commit()

    res_retry = await client.post(
        f"{ADMIN_JOB_PREFIX}/{tc_job_id}/retry", headers=admin_headers
    )
    assert res_retry.status_code == 202
    body = res_retry.json()
    assert body["job_id"] == str(tc_job_id)
    assert body["status"] == JobStatus.PENDING.value

    await db_session.refresh(tc_job)
    await db_session.refresh(video)
    event = await db_session.get(OutboxEvent, UUID(body["outbox_event_id"]))

    assert tc_job.status == JobStatus.PENDING
    assert tc_job.error_message is None
    assert tc_job.started_at is None
    assert tc_job.completed_at is None
    assert video.status == VideoStatus.TRANSCODING
    assert event is not None
    assert event.task_name == VIDEO_PROCESSING_TASK
    assert event.status == OutboxEventStatus.PENDING
    assert event.payload == {
        "video_id": str(video_id),
        "video_job_id": str(tc_job.id),
    }


@pytest.mark.asyncio
async def test_retry_admin_job_ai_moderation(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    owner_headers, _ = await register_and_login(client, db_session, USER_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    video_id = await create_video_id(client, owner_headers, caption="AI Retry Video")
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.FAILED

    nsfw_job = VideoJob(
        video_id=video_id,
        job_name=JobName.NSFW_MODERATING,
        status=JobStatus.FAILED,
        error_message="model timeout",
    )
    db_session.add(nsfw_job)
    await db_session.commit()
    nsfw_job_id = nsfw_job.id

    # Chưa có bản ghi AIModeration -> 409
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{nsfw_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # AIModeration không ở trạng thái FAILED -> 409
    moderation = AIModeration(
        video_id=video_id,
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.ALLOW,
        model_version=NSFW_MODEL_VERSION,
        review_threshold=Decimal("0.50"),
        block_threshold=Decimal("0.85"),
        max_score=Decimal("0.40"),
    )
    db_session.add(moderation)
    await db_session.commit()
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{nsfw_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Video ở trạng thái không hợp lệ (PUBLISHED) -> 409
    moderation.status = AIModerationStatus.FAILED
    moderation.max_score = None
    video.status = VideoStatus.PUBLISHED
    await db_session.commit()
    assert (
        await client.post(
            f"{ADMIN_JOB_PREFIX}/{nsfw_job_id}/retry", headers=admin_headers
        )
    ).status_code == 409

    # Hợp lệ -> 202, reset AIModeration, đổi video sang AI_MODERATING và tạo OutboxEvent
    video.status = VideoStatus.FAILED
    await db_session.commit()

    res_retry = await client.post(
        f"{ADMIN_JOB_PREFIX}/{nsfw_job_id}/retry", headers=admin_headers
    )
    assert res_retry.status_code == 202
    body = res_retry.json()

    await db_session.refresh(nsfw_job)
    await db_session.refresh(video)
    await db_session.refresh(moderation)
    event = await db_session.get(OutboxEvent, UUID(body["outbox_event_id"]))

    assert nsfw_job.status == JobStatus.PENDING
    assert nsfw_job.error_message is None
    assert video.status == VideoStatus.AI_MODERATING
    assert moderation.status == AIModerationStatus.PENDING
    assert moderation.max_score is None
    assert event is not None
    assert event.task_name == NSFW_MODERATION_TASK
    assert event.status == OutboxEventStatus.PENDING
    assert event.payload == {
        "video_id": str(video_id),
        "video_job_id": str(nsfw_job.id),
    }


@pytest.mark.asyncio
async def test_retry_admin_job_violence_moderation(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    owner_headers, _ = await register_and_login(client, db_session, USER_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    video_id = await create_video_id(client, owner_headers, caption="Violence Retry")
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.FAILED

    violence_job = VideoJob(
        video_id=video_id,
        job_name=JobName.VIOLENCE_MODERATING,
        status=JobStatus.FAILED,
        error_message="inference error",
    )
    moderation = AIModeration(
        video_id=video_id,
        category=AIModerationCategory.VIOLENCE,
        status=AIModerationStatus.FAILED,
        model_version=VIOLENCE_MODEL_VERSION,
        review_threshold=Decimal("0.50"),
        block_threshold=Decimal("0.85"),
        max_score=None,
    )
    db_session.add_all([violence_job, moderation])
    await db_session.commit()
    violence_job_id = violence_job.id

    res_retry = await client.post(
        f"{ADMIN_JOB_PREFIX}/{violence_job_id}/retry", headers=admin_headers
    )
    assert res_retry.status_code == 202
    body = res_retry.json()

    await db_session.refresh(violence_job)
    await db_session.refresh(video)
    await db_session.refresh(moderation)
    event = await db_session.get(OutboxEvent, UUID(body["outbox_event_id"]))

    assert violence_job.status == JobStatus.PENDING
    assert violence_job.error_message is None
    assert video.status == VideoStatus.AI_MODERATING
    assert moderation.status == AIModerationStatus.PENDING
    assert moderation.max_score is None
    assert event is not None
    assert event.task_name == VIOLENCE_MODERATION_TASK
    assert event.status == OutboxEventStatus.PENDING
    assert event.payload == {
        "video_id": str(video_id),
        "video_job_id": str(violence_job_id),
    }
