from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
from helpers import (
    VIDEO_PREFIX,
    create_video,
    create_video_id,
    make_user_data,
    make_video_payload,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    UserRole,
    VideoStatus,
    VideoVisibility,
)
from app.core.security import create_playback_token
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.video import Video
from app.models.video_job import VideoJob

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
OTHER_USER_DATA = make_user_data("otheruser", "other@example.com", "Other User")


@pytest.mark.asyncio
async def test_create_video_success_and_rollback(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    headers, _ = await register_and_login(client, db_session, OWNER_DATA)

    # Thành công -> 201, tạo Video và VideoJob(UPLOADING, PENDING)
    res = await create_video(client, headers)
    assert res.status_code == 201
    body = res.json()
    video_id = UUID(body["video_id"])
    assert body["storage_path"] == f"raw/{video_id}/source.mp4"
    assert body["expires_in"] == 600
    assert "ct=video/mp4&" in body["upload_url"]

    video = await db_session.get(Video, video_id)
    assert video is not None
    assert video.status == VideoStatus.UPLOADING
    assert video.mime_type == "video/mp4"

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
async def test_create_video_validation_error(
    client: AsyncClient, bad_override: dict, db_session: AsyncSession
):
    headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    res = await create_video(client, headers, make_video_payload(**bad_override))
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_complete_upload_flow_and_idempotency(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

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
    assert res_ok.json()["video_status"] == VideoStatus.TRANSCODING.value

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
async def test_thumbnail_upload_url_and_update_video(
    client: AsyncClient, fake_storage, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    video_id = await create_video_id(client, owner_headers)

    # Không phải owner xin URL thumbnail -> 403
    res_forb = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=other_headers
    )
    assert res_forb.status_code == 403

    # Video chưa PUBLISHED -> 409
    res_not_published = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=owner_headers
    )
    assert res_not_published.status_code == 409

    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Owner xin URL thumbnail khi video đã PUBLISHED -> 200 (mặc định jpeg)
    res_thumb = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url", headers=owner_headers
    )
    assert res_thumb.status_code == 200
    thumb_path = res_thumb.json()["thumbnail_path"]
    assert thumb_path == f"hls/{video_id}/thumb_update.jpg"

    # Owner xin URL thumbnail với PNG -> 200
    res_thumb_png = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url",
        json={"mime_type": "image/png"},
        headers=owner_headers,
    )
    assert res_thumb_png.status_code == 200
    png_path = res_thumb_png.json()["thumbnail_path"]
    assert png_path == f"hls/{video_id}/thumb_update.png"

    # Owner xin URL thumbnail với WEBP -> 200
    res_thumb_webp = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url",
        json={"mime_type": "image/webp"},
        headers=owner_headers,
    )
    assert res_thumb_webp.status_code == 200
    assert res_thumb_webp.json()["thumbnail_path"] == f"hls/{video_id}/thumb_update.webp"

    # mime_type không hợp lệ -> 422
    res_thumb_invalid = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/thumbnail/upload-url",
        json={"mime_type": "image/gif"},
        headers=owner_headers,
    )
    assert res_thumb_invalid.status_code == 422

    # Update thumbnail PNG đã tồn tại -> 200, giữ thumbnail_path cũ, đưa vào staging chờ duyệt
    fake_storage.files.add(png_path)
    res_update_png = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": png_path},
        headers=owner_headers,
    )
    assert res_update_png.status_code == 200
    assert res_update_png.json()["thumbnail_url"] is None
    await db_session.refresh(video)
    assert video.thumbnail_path is None
    assert video.pending_thumbnail_path is not None
    assert video.pending_thumbnail_path.startswith(f"hls/{video_id}/thumb_pending_")
    assert video.pending_thumbnail_path.endswith(".png")
    assert png_path not in fake_storage.files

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

    # Thumbnail rỗng 0 byte -> 422
    fake_storage.files.add(thumb_path)
    fake_storage.file_sizes[thumb_path] = 0
    res_empty_thumb = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": thumb_path},
        headers=owner_headers,
    )
    assert res_empty_thumb.status_code == 422

    # Thumbnail vượt quá 5 MiB -> 413
    fake_storage.file_sizes[thumb_path] = 5 * 1024 * 1024 + 1
    res_large_thumb = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": thumb_path},
        headers=owner_headers,
    )
    assert res_large_thumb.status_code == 413

    # Thumbnail hợp lệ đã tồn tại -> 200 (chờ AI duyệt, chưa ghi đè thumbnail_path)
    fake_storage.file_sizes[thumb_path] = 1024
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
    assert body["thumbnail_url"] is None
    assert body["allow_comments"] is False
    await db_session.refresh(video)
    assert video.thumbnail_path is None
    assert video.pending_thumbnail_path is not None
    assert video.pending_thumbnail_path.endswith(".jpg")


@pytest.mark.asyncio
async def test_list_and_get_videos_visibility(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    pub_id = await create_video_id(client, owner_headers, caption="Public Published")
    priv_id = await create_video_id(
        client,
        owner_headers,
        caption="Private Video",
        visibility=VideoVisibility.PRIVATE.value,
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
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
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
    # Xóa lại lần 2 -> 404
    assert (
        await client.delete(f"{VIDEO_PREFIX}/{video_id}", headers=owner_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_renew_video_upload_url(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    created = (await create_video(client, owner_headers)).json()
    video_id = created["video_id"]

    # Chưa đăng nhập -> 401
    assert (
        await client.post(f"{VIDEO_PREFIX}/{video_id}/upload-url")
    ).status_code == 401

    # Không phải owner -> 403
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/upload-url", headers=other_headers
        )
    ).status_code == 403

    # Video không tồn tại -> 404
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{uuid4()}/upload-url", headers=owner_headers
        )
    ).status_code == 404

    # Video đang UPLOADING -> 200
    res_ok = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/upload-url", headers=owner_headers
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert set(body.keys()) == {"video_id", "upload_url", "storage_path", "expires_in"}
    assert body["video_id"] == video_id
    assert body["storage_path"] == created["storage_path"]

    # Video đã chuyển sang TRANSCODING -> 409
    video = await db_session.get(Video, UUID(video_id))
    video.status = VideoStatus.TRANSCODING
    await db_session.commit()
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/upload-url", headers=owner_headers
        )
    ).status_code == 409


@pytest.mark.asyncio
async def test_video_playback_and_hls_playlist_rewriting(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    video_id = await create_video_id(client, owner_headers)
    video = await db_session.get(Video, video_id)

    # Video chưa PUBLISHED -> khách/user khác nhận 404
    assert (await client.get(f"{VIDEO_PREFIX}/{uuid4()}/playback")).status_code == 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/playback")
    ).status_code == 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/playback", headers=other_headers)
    ).status_code == 404

    # Owner nhưng chưa có hls_master_path -> 409
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/playback", headers=owner_headers)
    ).status_code == 409

    # Gán HLS playlist & publish
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    video.hls_master_path = f"hls/{video_id}/master.m3u8"
    await db_session.commit()

    master_key = f"hls/{video_id}/master.m3u8"
    variant_key = f"hls/{video_id}/720p/index.m3u8"
    fake_storage.file_contents[master_key] = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\n"
        "720p/index.m3u8\n"
    ).encode("utf-8")
    fake_storage.file_contents[variant_key] = (
        "#EXTM3U\n"
        "#EXTINF:4.0,\n"
        "segment_00000.ts\n"
        "#EXT-X-ENDLIST\n"
    ).encode("utf-8")

    # Public published -> khách lấy được playback_url
    res_pb = await client.get(f"{VIDEO_PREFIX}/{video_id}/playback")
    assert res_pb.status_code == 200
    pb_body = res_pb.json()
    assert set(pb_body.keys()) == {"playback_url", "expires_in"}
    parsed = urlparse(pb_body["playback_url"])
    token = parse_qs(parsed.query)["token"][0]

    # Thiếu query token -> 422; token sai -> 401; path traversal -> 400
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8")
    ).status_code == 422
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8",
            params={"token": "invalid-token"},
        )
    ).status_code == 401
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/hls/../secret.m3u8",
            params={"token": token},
        )
    ).status_code in (400, 404)

    # Token hết hạn -> 401
    expired_token, _ = create_playback_token(
        video_id=video_id,
        user_id=None,
        expires_delta=timedelta(seconds=-10),
    )
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8",
            params={"token": expired_token},
        )
    ).status_code == 401

    # Master playlist rewrite thành công
    res_master = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8",
        params={"token": token},
    )
    assert res_master.status_code == 200
    assert res_master.headers["content-type"].startswith(
        "application/vnd.apple.mpegurl"
    )
    assert res_master.headers["cache-control"] == "private, no-store"
    assert (
        f"/api/v1/videos/{video_id}/hls/720p/index.m3u8?token={token}"
        in res_master.text
    )

    # Media playlist rewrite segment sang presigned download URL
    res_variant = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/hls/720p/index.m3u8",
        params={"token": token},
    )
    assert res_variant.status_code == 200
    assert (
        f"https://fake-storage.local/download/hls/{video_id}/720p/segment_00000.ts"
        in res_variant.text
    )

    # Chuyển video sang PRIVATE -> token khách bị chặn (404), token owner vẫn xem (200)
    video.visibility = VideoVisibility.PRIVATE
    await db_session.commit()
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8",
            params={"token": token},
        )
    ).status_code == 404

    owner_pb = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/playback", headers=owner_headers
    )
    assert owner_pb.status_code == 200
    owner_token = parse_qs(urlparse(owner_pb.json()["playback_url"]).query)["token"][0]
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/hls/master.m3u8",
            params={"token": owner_token},
        )
    ).status_code == 200

    # Video của owner vẫn xác thực đúng owner_id trong token
    assert owner_id is not None


@pytest.mark.asyncio
async def test_video_edge_cases_empty_upload_and_permissions(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    created = (await create_video(client, owner_headers)).json()
    video_id = created["video_id"]
    storage_path = created["storage_path"]

    # File upload rỗng 0 byte -> 409
    fake_storage.files.add(storage_path)
    fake_storage.file_sizes[storage_path] = 0
    res_empty = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/complete-upload", headers=owner_headers
    )
    assert res_empty.status_code in (400, 409)

    # PATCH /videos/{id}: chưa đăng nhập (401), không phải owner (403), 404
    assert (
        await client.patch(f"{VIDEO_PREFIX}/{video_id}", json={"caption": "X"})
    ).status_code == 401
    assert (
        await client.patch(
            f"{VIDEO_PREFIX}/{video_id}",
            json={"caption": "X"},
            headers=other_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"{VIDEO_PREFIX}/{uuid4()}",
            json={"caption": "X"},
            headers=owner_headers,
        )
    ).status_code == 404

    # PATCH thumbnail_path khi video chưa PUBLISHED -> 409
    assert (
        await client.patch(
            f"{VIDEO_PREFIX}/{video_id}",
            json={"thumbnail_path": f"hls/{video_id}/thumb.jpg"},
            headers=owner_headers,
        )
    ).status_code == 409

    # PATCH thumbnail_path=None để xóa thumbnail -> 200
    res_clear_thumb = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"thumbnail_path": None},
        headers=owner_headers,
    )
    assert res_clear_thumb.status_code == 200
    assert res_clear_thumb.json()["thumbnail_url"] is None

    # DELETE: chưa đăng nhập (401), không phải owner (403), không tồn tại (404)
    assert (await client.delete(f"{VIDEO_PREFIX}/{video_id}")).status_code == 401
    assert (
        await client.delete(f"{VIDEO_PREFIX}/{video_id}", headers=other_headers)
    ).status_code == 403
    assert (
        await client.delete(f"{VIDEO_PREFIX}/{uuid4()}", headers=owner_headers)
    ).status_code == 404

    # GET /videos/ validation query params & filter theo status/visibility
    assert (
        await client.get(f"{VIDEO_PREFIX}/", params={"page": 0})
    ).status_code == 422
    assert (
        await client.get(f"{VIDEO_PREFIX}/", params={"status": "INVALID"})
    ).status_code == 422
    res_filtered = await client.get(
        f"{VIDEO_PREFIX}/",
        params={
            "owner_id": owner_id,
            "status": VideoStatus.UPLOADING.value,
            "visibility": VideoVisibility.PUBLIC.value,
        },
        headers=owner_headers,
    )
    assert res_filtered.status_code == 200
    assert [item["id"] for item in res_filtered.json()["items"]] == [video_id]


@pytest.mark.asyncio
async def test_get_owner_video_ai_moderations(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    mod_data = make_user_data("modownerai", "modownerai@example.com", "Mod User")
    mod_headers, mod_id = await register_and_login(client, db_session, mod_data)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers)
    deleted_video_id = await create_video_id(client, owner_headers)
    deleted_video = await db_session.get(Video, deleted_video_id)
    deleted_video.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Chưa đăng nhập -> 401
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/ai-moderations")
    ).status_code == 401

    # Không tồn tại hoặc đã xóa -> 404
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{uuid4()}/ai-moderations", headers=owner_headers
        )
    ).status_code == 404
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{deleted_video_id}/ai-moderations", headers=owner_headers
        )
    ).status_code == 404

    # Không phải owner (user khác hoặc moderator gọi endpoint owner) -> 403
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/ai-moderations", headers=other_headers
        )
    ).status_code == 403
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/{video_id}/ai-moderations", headers=mod_headers
        )
    ).status_code == 403

    # Mới tạo chưa chạy AI -> 200 []
    res_empty = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/ai-moderations", headers=owner_headers
    )
    assert res_empty.status_code == 200
    assert res_empty.json() == []

    # Tạo 2 bản ghi NSFW (khác model_version) và 1 bản ghi VIOLENCE
    now = datetime.now(timezone.utc)
    nsfw_old = AIModeration(
        video_id=video_id,
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.ALLOW,
        max_score=Decimal("0.1000"),
        review_threshold=Decimal("0.6000"),
        block_threshold=Decimal("0.9800"),
        model_version="resnet50_nsfw_v1",
        created_at=now - timedelta(minutes=5),
    )
    nsfw_latest = AIModeration(
        video_id=video_id,
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.REVIEW,
        max_score=Decimal("0.7500"),
        review_threshold=Decimal("0.6000"),
        block_threshold=Decimal("0.9800"),
        model_version="resnet50_nsfw_v2",
        created_at=now,
    )
    violence_mod = AIModeration(
        video_id=video_id,
        category=AIModerationCategory.VIOLENCE,
        status=AIModerationStatus.ALLOW,
        max_score=Decimal("0.0500"),
        review_threshold=Decimal("0.1500"),
        block_threshold=Decimal("0.8500"),
        model_version="slowfast_r50_violence_v1",
        created_at=now,
    )
    db_session.add_all([nsfw_old, nsfw_latest, violence_mod])
    await db_session.flush()

    ev_late = AIModerationEvidence(
        ai_moderation_id=nsfw_latest.id,
        start_time_ms=8000,
        end_time_ms=10000,
        max_score=Decimal("0.7500"),
    )
    ev_early = AIModerationEvidence(
        ai_moderation_id=nsfw_latest.id,
        start_time_ms=2000,
        end_time_ms=4000,
        max_score=Decimal("0.6800"),
    )
    db_session.add_all([ev_late, ev_early])
    await db_session.commit()

    res = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/ai-moderations", headers=owner_headers
    )
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 2
    assert [item["category"] for item in items] == [
        AIModerationCategory.NSFW.value,
        AIModerationCategory.VIOLENCE.value,
    ]
    assert items[0]["id"] == str(nsfw_latest.id)
    assert items[0]["status"] == AIModerationStatus.REVIEW.value
    assert [ev["start_time_ms"] for ev in items[0]["evidences"]] == [2000, 8000]
    assert items[1]["id"] == str(violence_mod.id)
    assert items[1]["evidences"] == []

    # Không lộ các trường cấu hình kỹ thuật nội bộ
    for item in items:
        assert "model_version" not in item
        assert "review_threshold" not in item
        assert "block_threshold" not in item


@pytest.mark.asyncio
async def test_staff_can_play_rejected_and_private_videos(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    mod_headers, mod_id = await register_and_login(
        client,
        db_session,
        make_user_data("modplay", "modplay@example.com", "Mod Play"),
    )
    admin_headers, admin_id = await register_and_login(
        client,
        db_session,
        make_user_data("adminplay", "adminplay@example.com", "Admin Play"),
    )
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    rej_id = await create_video_id(client, owner_headers, caption="Rejected Play")
    priv_id = await create_video_id(
        client,
        owner_headers,
        caption="Private Play",
        visibility=VideoVisibility.PRIVATE.value,
    )
    for vid, vid_status in (
        (rej_id, VideoStatus.REJECTED),
        (priv_id, VideoStatus.PUBLISHED),
    ):
        video = await db_session.get(Video, vid)
        video.status = vid_status
        video.hls_master_path = f"hls/{vid}/master.m3u8"
        fake_storage.file_contents[f"hls/{vid}/master.m3u8"] = (
            "#EXTM3U\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\n"
            "720p/index.m3u8\n"
        ).encode("utf-8")
    await db_session.commit()

    # Người dùng thường không xem được video REJECTED hoặc PRIVATE
    assert (
        await client.get(f"{VIDEO_PREFIX}/{rej_id}/playback", headers=other_headers)
    ).status_code == 404
    assert (
        await client.get(f"{VIDEO_PREFIX}/{priv_id}/playback", headers=other_headers)
    ).status_code == 404

    # MODERATOR và ADMIN phát được cả video REJECTED lẫn PRIVATE
    for staff_headers in (mod_headers, admin_headers):
        for vid in (rej_id, priv_id):
            res_pb = await client.get(
                f"{VIDEO_PREFIX}/{vid}/playback", headers=staff_headers
            )
            assert res_pb.status_code == 200
            token = parse_qs(urlparse(res_pb.json()["playback_url"]).query)["token"][0]
            res_master = await client.get(
                f"{VIDEO_PREFIX}/{vid}/hls/master.m3u8",
                params={"token": token},
            )
            assert res_master.status_code == 200
