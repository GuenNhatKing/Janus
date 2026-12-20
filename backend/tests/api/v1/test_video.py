from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobName, JobStatus, VideoStatus, VideoVisibility
from app.models.video import Video
from app.models.video_job import VideoJob

AUTH_PREFIX = "/api/v1/auth"
VIDEO_PREFIX = "/api/v1/videos"

OWNER_DATA = {
    "email": "owner@example.com",
    "username": "owneruser",
    "display_name": "Owner User",
    "password": "Password123!",
}

OTHER_USER_DATA = {
    "email": "other@example.com",
    "username": "otheruser",
    "display_name": "Other User",
    "password": "Password123!",
}

VIDEO_CREATE_PAYLOAD = {
    "mime_type": "video/mp4",
    "size_bytes": 1024 * 1024,
    "caption": "Video test",
    "description": "Mo ta video test",
    "visibility": VideoVisibility.PUBLIC.value,
    "allow_comments": True,
}


async def register_and_login(
    client: AsyncClient, user_data: dict
) -> tuple[dict[str, str], str]:
    reg_res = await client.post(f"{AUTH_PREFIX}/register", json=user_data)
    assert reg_res.status_code == 201
    user_id = reg_res.json()["id"]

    login_res = await client.post(
        f"{AUTH_PREFIX}/login",
        data={"username": user_data["username"], "password": user_data["password"]},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


async def create_video(
    client: AsyncClient, headers: dict[str, str], payload: dict = VIDEO_CREATE_PAYLOAD
):
    return await client.post(f"{VIDEO_PREFIX}/", json=payload, headers=headers)


@pytest.mark.asyncio
async def test_create_video_success_and_rollback(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    headers, _ = await register_and_login(client, OWNER_DATA)

    # Thành công -> 201, tạo Video và VideoJob(UPLOADING, PENDING)
    res = await create_video(client, headers)
    assert res.status_code == 201
    body = res.json()
    video_id = UUID(body["video_id"])
    assert body["storage_path"] == f"raw/{video_id}/source.mp4"
    assert body["expires_in"] == 600
    assert "upload_url" in body

    video = await db_session.get(Video, video_id)
    assert video is not None
    assert video.status == VideoStatus.PROCESSING

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(VideoJob.video_id == video_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(jobs) == 1
    assert jobs[0].job_name == JobName.UPLOADING
    assert jobs[0].status == JobStatus.PENDING

    # Storage lỗi -> rollback, không tạo thêm video
    fake_storage.fail_presign = True
    with pytest.raises(RuntimeError):
        await create_video(client, headers)

    all_videos = (await db_session.execute(select(Video))).scalars().all()
    assert len(all_videos) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_override",
    [
        {"mime_type": "video/avi"},
        {"size_bytes": 0},
        {"size_bytes": -10},
    ],
)
async def test_create_video_validation_error(client: AsyncClient, bad_override: dict):
    headers, _ = await register_and_login(client, OWNER_DATA)
    payload = {**VIDEO_CREATE_PAYLOAD, **bad_override}
    res = await create_video(client, headers, payload)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_complete_upload_flow_and_idempotency(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, _ = await register_and_login(client, OWNER_DATA)
    other_headers, _ = await register_and_login(client, OTHER_USER_DATA)

    created = (await create_video(client, owner_headers)).json()
    video_id = created["video_id"]
    storage_path = created["storage_path"]

    # Không phải owner -> 403
    res_forbidden = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=other_headers
    )
    assert res_forbidden.status_code == 403

    # File chưa có trên storage -> 409
    res_missing = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=owner_headers
    )
    assert res_missing.status_code == 409

    # File đã upload -> 200, chuyển job UPLOADING -> SUCCEEDED & tạo TRANSCODING
    fake_storage.files.add(storage_path)
    res_ok = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=owner_headers
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["video_status"] == VideoStatus.PROCESSING.value

    # Gọi lại lần 2 -> idempotent, không tạo thêm job TRANSCODING
    res_again = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=owner_headers
    )
    assert res_again.status_code == 200

    jobs = (
        (
            await db_session.execute(
                select(VideoJob).where(VideoJob.video_id == UUID(video_id))
            )
        )
        .scalars()
        .all()
    )
    assert len(jobs) == 2
    jobs_by_name = {job.job_name: job for job in jobs}
    assert jobs_by_name[JobName.UPLOADING].status == JobStatus.SUCCEEDED
    assert jobs_by_name[JobName.UPLOADING].completed_at is not None
    assert jobs_by_name[JobName.TRANSCODING].status == JobStatus.PENDING


@pytest.mark.asyncio
async def test_thumbnail_upload_url_and_update_video(client: AsyncClient, fake_storage):
    owner_headers, _ = await register_and_login(client, OWNER_DATA)
    other_headers, _ = await register_and_login(client, OTHER_USER_DATA)

    video_id = (await create_video(client, owner_headers)).json()["video_id"]

    # Không phải owner xin URL thumbnail -> 403
    res_forb = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=other_headers
    )
    assert res_forb.status_code == 403

    # Owner xin URL thumbnail -> 200
    res_thumb = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=owner_headers
    )
    assert res_thumb.status_code == 200
    thumb_path = res_thumb.json()["thumbnail_path"]
    assert thumb_path == f"hls/{video_id}/thumb.jpg"

    # Update null cho visibility -> 422
    res_null = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"visibility": None},
        headers=owner_headers,
    )
    assert res_null.status_code == 422

    # Update sai thumbnail_path -> 400
    res_bad_path = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": f"hls/{video_id}/wrong.png"},
        headers=owner_headers,
    )
    assert res_bad_path.status_code == 400

    # Thumbnail chưa upload lên storage -> 404
    res_not_found = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": thumb_path},
        headers=owner_headers,
    )
    assert res_not_found.status_code == 404

    # Thumbnail đã tồn tại -> 200
    fake_storage.files.add(thumb_path)
    res_update = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={
            "caption": "Caption moi",
            "thumbnail_path": thumb_path,
            "allow_comments": False,
        },
        headers=owner_headers,
    )
    assert res_update.status_code == 200
    body = res_update.json()
    assert body["caption"] == "Caption moi"
    assert body["thumbnail_path"] == thumb_path
    assert body["allow_comments"] is False


@pytest.mark.asyncio
async def test_list_and_get_videos_visibility(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, OWNER_DATA)
    other_headers, _ = await register_and_login(client, OTHER_USER_DATA)

    pub_id = UUID(
        (
            await create_video(
                client,
                owner_headers,
                {**VIDEO_CREATE_PAYLOAD, "caption": "Public Published"},
            )
        ).json()["video_id"]
    )
    priv_id = UUID(
        (
            await create_video(
                client,
                owner_headers,
                {
                    **VIDEO_CREATE_PAYLOAD,
                    "caption": "Private Video",
                    "visibility": VideoVisibility.PRIVATE.value,
                },
            )
        ).json()["video_id"]
    )

    pub_video = await db_session.get(Video, pub_id)
    pub_video.status = VideoStatus.PUBLISHED
    pub_video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Khách chưa đăng nhập chỉ thấy video public + published
    res_guest = await client.get(f"{VIDEO_PREFIX}/")
    assert res_guest.status_code == 200
    assert [item["id"] for item in res_guest.json()["items"]] == [str(pub_id)]

    # Khách hoặc user khác truyền owner_id -> 403
    assert (
        await client.get(f"{VIDEO_PREFIX}/", params={"owner_id": owner_id})
    ).status_code == 403
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/",
            params={"owner_id": owner_id},
            headers=other_headers,
        )
    ).status_code == 403

    # Owner truyền owner_id của chính mình -> thấy cả 2
    res_owner = await client.get(
        f"{VIDEO_PREFIX}/",
        params={"owner_id": owner_id},
        headers=owner_headers,
    )
    assert res_owner.status_code == 200
    assert res_owner.json()["total"] == 2

    # Tìm kiếm theo search (case-insensitive)
    res_search = await client.get(
        f"{VIDEO_PREFIX}/", params={"search": "public"}, headers=owner_headers
    )
    assert res_search.status_code == 200
    assert [item["id"] for item in res_search.json()["items"]] == [str(pub_id)]

    # Chi tiết video private: owner xem được (200), khách/user khác nhận 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{priv_id}", headers=owner_headers)
    ).status_code == 200
    assert (await client.get(f"{VIDEO_PREFIX}/{priv_id}")).status_code == 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{priv_id}", headers=other_headers)
    ).status_code == 404
    assert (await client.get(f"{VIDEO_PREFIX}/{uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_delete_video_storage_failure_and_success(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, _ = await register_and_login(client, OWNER_DATA)
    created = (await create_video(client, owner_headers)).json()
    video_id = created["video_id"]
    raw_key = created["storage_path"]
    hls_key = f"hls/{video_id}/master.m3u8"
    fake_storage.files.update({raw_key, hls_key})

    # Xóa storage thất bại -> 502 và chưa soft-delete trong DB
    fake_storage.fail_delete_keys = [raw_key]
    res_fail = await client.delete(f"{VIDEO_PREFIX}/{video_id}", headers=owner_headers)
    assert res_fail.status_code == 502
    video = await db_session.get(Video, UUID(video_id))
    assert video.deleted_at is None

    # Xóa thành công -> 200, xóa file trên storage & set deleted_at
    fake_storage.fail_delete_keys = []
    res_ok = await client.delete(f"{VIDEO_PREFIX}/{video_id}", headers=owner_headers)
    assert res_ok.status_code == 200
    assert set(fake_storage.deleted_keys) == {raw_key, hls_key}

    await db_session.refresh(video)
    assert video.deleted_at is not None

    # Xem lại video đã xóa -> 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}", headers=owner_headers)
    ).status_code == 404
