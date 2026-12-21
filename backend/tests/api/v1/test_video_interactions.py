from datetime import datetime, timezone
from uuid import uuid4

import pytest
from helpers import (
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AppealStatus,
    ReportStatus,
    VideoStatus,
    VideoViolationType,
)
from app.models.label import Label
from app.models.video import Video
from app.models.video_bookmark import VideoBookmark
from app.models.video_label import VideoLabel

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
OTHER_USER_DATA = make_user_data("otheruser", "other@example.com", "Other User")


@pytest.mark.asyncio
async def test_update_video_labels(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    video_id = await create_video_id(client, owner_headers)

    label_1 = Label(name="Music", slug="music", description="Music videos")
    label_2 = Label(name="Gaming", slug="gaming", description="Gaming videos")
    db_session.add_all([label_1, label_2])
    await db_session.commit()
    await db_session.refresh(label_1)
    await db_session.refresh(label_2)

    # Chưa đăng nhập -> 401
    assert (
        await client.put(
            f"{VIDEO_PREFIX}/{video_id}/labels",
            json={"label_ids": [str(label_1.id)]},
        )
    ).status_code == 401

    # Không phải owner -> 403
    assert (
        await client.put(
            f"{VIDEO_PREFIX}/{video_id}/labels",
            json={"label_ids": [str(label_1.id)]},
            headers=other_headers,
        )
    ).status_code == 403

    # Label không tồn tại -> 404
    assert (
        await client.put(
            f"{VIDEO_PREFIX}/{video_id}/labels",
            json={"label_ids": [str(label_1.id), str(uuid4())]},
            headers=owner_headers,
        )
    ).status_code == 404

    # Field thừa bị chặn bởi extra="forbid" -> 422
    assert (
        await client.put(
            f"{VIDEO_PREFIX}/{video_id}/labels",
            json={"label_ids": [str(label_1.id)], "extra": True},
            headers=owner_headers,
        )
    ).status_code == 422

    # Owner gán labels (có trùng lặp) -> 200, loại trùng và giữ đúng thứ tự
    res_ok = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/labels",
        json={"label_ids": [str(label_2.id), str(label_1.id), str(label_2.id)]},
        headers=owner_headers,
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["video_id"] == str(video_id)
    assert [item["id"] for item in body["labels"]] == [
        str(label_2.id),
        str(label_1.id),
    ]

    # Gửi danh sách rỗng -> xóa hết label của video
    res_clear = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/labels",
        json={"label_ids": []},
        headers=owner_headers,
    )
    assert res_clear.status_code == 200
    assert res_clear.json()["labels"] == []

    remaining = (
        (
            await db_session.execute(
                select(VideoLabel).where(VideoLabel.video_id == video_id)
            )
        )
        .scalars()
        .all()
    )
    assert remaining == []


@pytest.mark.asyncio
async def test_like_and_unlike_video(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    video_id = await create_video_id(client, owner_headers)

    # Chưa đăng nhập -> 401
    assert (await client.put(f"{VIDEO_PREFIX}/{video_id}/like")).status_code == 401
    assert (await client.delete(f"{VIDEO_PREFIX}/{video_id}/like")).status_code == 401

    # Video chưa publish -> user khác không thấy -> 404
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=other_headers)
    ).status_code == 404

    # Publish video
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Like thành công -> like_count = 1
    res_like = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/like", headers=other_headers
    )
    assert res_like.status_code == 200
    await db_session.refresh(video)
    assert video.like_count == 1

    # Like lại lần 2 -> idempotent, like_count vẫn = 1
    res_like_again = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/like", headers=other_headers
    )
    assert res_like_again.status_code == 200
    await db_session.refresh(video)
    assert video.like_count == 1

    # Unlike thành công -> like_count = 0
    res_unlike = await client.delete(
        f"{VIDEO_PREFIX}/{video_id}/like", headers=other_headers
    )
    assert res_unlike.status_code == 200
    await db_session.refresh(video)
    assert video.like_count == 0

    # Unlike lại lần 2 -> idempotent, like_count không âm
    res_unlike_again = await client.delete(
        f"{VIDEO_PREFIX}/{video_id}/like", headers=other_headers
    )
    assert res_unlike_again.status_code == 200
    await db_session.refresh(video)
    assert video.like_count == 0


@pytest.mark.asyncio
async def test_bookmark_and_unbookmark_video(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    video_id = await create_video_id(client, owner_headers)

    # Chưa đăng nhập -> 401
    assert (await client.put(f"{VIDEO_PREFIX}/{video_id}/bookmark")).status_code == 401
    assert (
        await client.delete(f"{VIDEO_PREFIX}/{video_id}/bookmark")
    ).status_code == 401

    # Video chưa publish -> user khác nhận 404
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/bookmark", headers=other_headers)
    ).status_code == 404

    # Publish video
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Bookmark & gọi lại lần 2 (idempotent) -> chỉ có 1 bản ghi
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/bookmark", headers=other_headers)
    ).status_code == 200
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/bookmark", headers=other_headers)
    ).status_code == 200

    bookmarks = (
        (
            await db_session.execute(
                select(VideoBookmark).where(VideoBookmark.video_id == video_id)
            )
        )
        .scalars()
        .all()
    )
    assert len(bookmarks) == 1

    # Unbookmark & gọi lại lần 2 (idempotent) -> xóa sạch bản ghi
    assert (
        await client.delete(
            f"{VIDEO_PREFIX}/{video_id}/bookmark", headers=other_headers
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"{VIDEO_PREFIX}/{video_id}/bookmark", headers=other_headers
        )
    ).status_code == 200

    bookmarks_after = (
        (
            await db_session.execute(
                select(VideoBookmark).where(VideoBookmark.video_id == video_id)
            )
        )
        .scalars()
        .all()
    )
    assert bookmarks_after == []


@pytest.mark.asyncio
async def test_create_video_report(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    video_id = await create_video_id(client, owner_headers)

    report_payload = {
        "violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value,
        "detail": "  Vi pham ban quyen  ",
    }

    # Chưa đăng nhập -> 401
    assert (
        await client.post(f"{VIDEO_PREFIX}/{video_id}/reports", json=report_payload)
    ).status_code == 401

    # Video chưa publish -> user khác nhận 404
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json=report_payload,
            headers=other_headers,
        )
    ).status_code == 404

    # Publish video
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Owner tự report video của mình -> 403
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json=report_payload,
            headers=owner_headers,
        )
    ).status_code == 403

    # Validation lỗi: detail chỉ có khoảng trắng hoặc field thừa -> 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json={**report_payload, "detail": "   "},
            headers=other_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json={**report_payload, "extra": "x"},
            headers=other_headers,
        )
    ).status_code == 422

    # User khác report hợp lệ -> 201
    res_ok = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/reports",
        json=report_payload,
        headers=other_headers,
    )
    assert res_ok.status_code == 201
    body = res_ok.json()
    assert body["video_id"] == str(video_id)
    assert body["violation_type"] == VideoViolationType.COPYRIGHT_INFRINGEMENT.value
    assert body["detail"] == "Vi pham ban quyen"
    assert body["status"] == ReportStatus.OPEN.value

    # Report lại lần 2 -> 409
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/reports",
            json=report_payload,
            headers=other_headers,
        )
    ).status_code == 409


@pytest.mark.asyncio
async def test_create_video_appeal(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)
    video_id = await create_video_id(client, owner_headers)

    appeal_payload = {"detail": "  Video khong vi pham chinh sach  "}

    # Chưa đăng nhập -> 401
    assert (
        await client.post(f"{VIDEO_PREFIX}/{video_id}/appeals", json=appeal_payload)
    ).status_code == 401

    # Không phải owner -> 403
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/appeals",
            json=appeal_payload,
            headers=other_headers,
        )
    ).status_code == 403

    # Video chưa ở trạng thái REJECTED -> 409
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/appeals",
            json=appeal_payload,
            headers=owner_headers,
        )
    ).status_code == 409

    # Chuyển video sang REJECTED
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.REJECTED
    await db_session.commit()

    # Validation lỗi: detail rỗng/khoảng trắng -> 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/appeals",
            json={"detail": "   "},
            headers=owner_headers,
        )
    ).status_code == 422

    # Owner gửi appeal hợp lệ -> 201
    res_ok = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/appeals",
        json=appeal_payload,
        headers=owner_headers,
    )
    assert res_ok.status_code == 201
    body = res_ok.json()
    assert body["video_id"] == str(video_id)
    assert body["detail"] == "Video khong vi pham chinh sach"
    assert body["status"] == AppealStatus.OPEN.value

    # Đã có đơn appeal đang OPEN -> 409
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/appeals",
            json=appeal_payload,
            headers=owner_headers,
        )
    ).status_code == 409
