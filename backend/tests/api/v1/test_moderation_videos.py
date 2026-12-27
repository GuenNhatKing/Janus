from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from helpers import (
    MOD_VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
    set_video_status,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ModerationStatus,
    UserRole,
    VideoStatus,
    VideoVisibility,
)
from app.models.video import Video

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
MOD_1_DATA = make_user_data("modone", "mod1@example.com", "Mod One")
MOD_2_DATA = make_user_data("modtwo", "mod2@example.com", "Mod Two")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")


@pytest.mark.asyncio
async def test_moderation_videos_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    video_id = await create_video_id(client, user_headers)
    await set_video_status(db_session, video_id, VideoStatus.PENDING_REVIEW)
    review_payload = {"status": ModerationStatus.APPROVE.value}

    # Chưa đăng nhập -> 401
    assert (await client.get(MOD_VIDEO_PREFIX)).status_code == 401
    assert (await client.get(f"{MOD_VIDEO_PREFIX}/{video_id}")).status_code == 401
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim")
    ).status_code == 401
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/release")
    ).status_code == 401
    assert (
        await client.get(f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews")
    ).status_code == 401
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json=review_payload,
        )
    ).status_code == 401

    # USER thường bị chặn toàn bộ -> 403
    assert (await client.get(MOD_VIDEO_PREFIX, headers=user_headers)).status_code == 403
    assert (
        await client.get(f"{MOD_VIDEO_PREFIX}/{video_id}", headers=user_headers)
    ).status_code == 403
    assert (
        await client.get(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews", headers=user_headers
        )
    ).status_code == 403
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=user_headers)
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=user_headers
        )
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json=review_payload,
            headers=user_headers,
        )
    ).status_code == 403

    # ADMIN và SUPER_ADMIN: chỉ được xem (GET -> 200), không được kiểm duyệt (POST -> 403)
    for headers in (admin_headers, super_headers):
        assert (await client.get(MOD_VIDEO_PREFIX, headers=headers)).status_code == 200
        assert (
            await client.get(f"{MOD_VIDEO_PREFIX}/{video_id}", headers=headers)
        ).status_code == 200
        assert (
            await client.get(
                f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews", headers=headers
            )
        ).status_code == 200

        assert (
            await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=headers)
        ).status_code == 403
        assert (
            await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=headers)
        ).status_code == 403
        assert (
            await client.post(
                f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
                json=review_payload,
                headers=headers,
            )
        ).status_code == 403


@pytest.mark.asyncio
async def test_list_and_get_moderation_videos(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_1_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    vid_pub = await create_video_id(
        client,
        owner_headers,
        caption="Music Pending",
        visibility=VideoVisibility.PUBLIC.value,
    )
    vid_priv = await create_video_id(
        client,
        owner_headers,
        caption="Private Pending",
        visibility=VideoVisibility.PRIVATE.value,
    )
    vid_processing = await create_video_id(
        client, owner_headers, caption="Still Processing"
    )
    vid_deleted = await create_video_id(
        client, owner_headers, caption="Deleted Pending"
    )

    await set_video_status(db_session, vid_pub, VideoStatus.PENDING_REVIEW)
    await set_video_status(db_session, vid_priv, VideoStatus.PENDING_REVIEW)
    deleted_video = await set_video_status(
        db_session, vid_deleted, VideoStatus.PENDING_REVIEW
    )
    deleted_video.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Claim vid_pub để test filter is_claimed
    res_claim = await client.post(
        f"{MOD_VIDEO_PREFIX}/{vid_pub}/claim", headers=mod_headers
    )
    assert res_claim.status_code == 200

    # Hàng đợi chỉ chứa video PENDING_REVIEW và chưa xóa (2 video)
    res_all = await client.get(MOD_VIDEO_PREFIX, headers=mod_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 2
    assert {v["id"] for v in res_all.json()["items"]} == {str(vid_pub), str(vid_priv)}
    assert str(vid_processing) not in [v["id"] for v in res_all.json()["items"]]

    # Filter theo is_claimed, visibility, owner_id, search
    res_claimed = await client.get(
        MOD_VIDEO_PREFIX, params={"is_claimed": True}, headers=mod_headers
    )
    assert res_claimed.status_code == 200
    assert [v["id"] for v in res_claimed.json()["items"]] == [str(vid_pub)]

    res_unclaimed = await client.get(
        MOD_VIDEO_PREFIX, params={"is_claimed": False}, headers=mod_headers
    )
    assert res_unclaimed.status_code == 200
    assert [v["id"] for v in res_unclaimed.json()["items"]] == [str(vid_priv)]

    res_vis = await client.get(
        MOD_VIDEO_PREFIX,
        params={"visibility": VideoVisibility.PRIVATE.value, "owner_id": owner_id},
        headers=mod_headers,
    )
    assert res_vis.status_code == 200
    assert [v["id"] for v in res_vis.json()["items"]] == [str(vid_priv)]

    res_search = await client.get(
        MOD_VIDEO_PREFIX, params={"search": "music"}, headers=mod_headers
    )
    assert res_search.status_code == 200
    assert [v["id"] for v in res_search.json()["items"]] == [str(vid_pub)]

    # Phân trang & validation query params
    res_page = await client.get(
        MOD_VIDEO_PREFIX, params={"page": 1, "page_size": 1}, headers=mod_headers
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

    assert (
        await client.get(MOD_VIDEO_PREFIX, params={"page": 0}, headers=mod_headers)
    ).status_code == 422
    assert (
        await client.get(
            MOD_VIDEO_PREFIX, params={"page_size": 101}, headers=mod_headers
        )
    ).status_code == 422

    # Chi tiết video cho moderator: trả về kèm owner và claimed_by
    res_detail = await client.get(f"{MOD_VIDEO_PREFIX}/{vid_pub}", headers=mod_headers)
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert detail["id"] == str(vid_pub)
    assert detail["owner"]["id"] == owner_id
    assert detail["claimed_by"]["id"] == mod_id
    assert detail["claimed_at"] is not None

    # Video không tồn tại hoặc đã xóa -> 404
    assert (
        await client.get(f"{MOD_VIDEO_PREFIX}/{uuid4()}", headers=mod_headers)
    ).status_code == 404
    assert (
        await client.get(f"{MOD_VIDEO_PREFIX}/{vid_deleted}", headers=mod_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_claim_and_release_moderation_video(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    mod_2_headers, mod_2_id = await register_and_login(client, db_session, MOD_2_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, mod_2_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers)

    # Video không tồn tại -> 404
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{uuid4()}/claim", headers=mod_1_headers)
    ).status_code == 404
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{uuid4()}/release", headers=mod_1_headers
        )
    ).status_code == 404

    # Video chưa ở trạng thái PENDING_REVIEW -> 409
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers)
    ).status_code == 409
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=mod_1_headers
        )
    ).status_code == 409

    await set_video_status(db_session, video_id, VideoStatus.PENDING_REVIEW)

    # Chưa claim mà release -> 409
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=mod_1_headers
        )
    ).status_code == 409

    # Mod 1 claim thành công -> 200
    res_claim = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers
    )
    assert res_claim.status_code == 200
    assert res_claim.json()["claimed_by"]["id"] == mod_1_id

    # Mod 1 claim lại lần 2 -> idempotent 200
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers)
    ).status_code == 200

    # Mod 2 cố claim video đang được Mod 1 giữ -> 409
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_2_headers)
    ).status_code == 409

    # Mod 2 cố release video đang được Mod 1 giữ -> 403
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=mod_2_headers
        )
    ).status_code == 403

    # Mod 1 release thành công -> 200, claimed_by = None
    res_release = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/release", headers=mod_1_headers
    )
    assert res_release.status_code == 200
    assert res_release.json()["claimed_by"] is None
    assert res_release.json()["claimed_at"] is None

    # Sau khi release, Mod 2 có thể claim -> 200
    res_claim_2 = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_2_headers
    )
    assert res_claim_2.status_code == 200
    assert res_claim_2.json()["claimed_by"]["id"] == mod_2_id


@pytest.mark.asyncio
async def test_create_moderation_review_and_history(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    mod_2_headers, mod_2_id = await register_and_login(client, db_session, MOD_2_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, mod_2_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers)
    await set_video_status(db_session, video_id, VideoStatus.PENDING_REVIEW)

    # Validation payload lỗi -> 422
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.REJECT.value},
            headers=mod_1_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={
                "status": ModerationStatus.APPROVE.value,
                "reject_reason": "Khong duoc phep co ly do",
            },
            headers=mod_1_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.REJECT.value, "reject_reason": "   "},
            headers=mod_1_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value, "extra": True},
            headers=mod_1_headers,
        )
    ).status_code == 422

    # Video không tồn tại -> 404
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{uuid4()}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value},
            headers=mod_1_headers,
        )
    ).status_code == 404
    assert (
        await client.get(
            f"{MOD_VIDEO_PREFIX}/{uuid4()}/moderation-reviews",
            headers=mod_1_headers,
        )
    ).status_code == 404

    # Chưa claim mà review -> 409
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value},
            headers=mod_1_headers,
        )
    ).status_code == 409

    # Mod 1 claim video
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers)
    ).status_code == 200

    # Mod 2 (không phải người claim) cố review -> 403
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value},
            headers=mod_2_headers,
        )
    ).status_code == 403

    # Mod 1 từ chối video hợp lệ -> 201, tự động nhả claim
    res_review = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
        json={
            "status": ModerationStatus.REJECT.value,
            "reject_reason": "  Noi dung vi pham  ",
        },
        headers=mod_1_headers,
    )
    assert res_review.status_code == 201
    review = res_review.json()
    assert review["video_id"] == str(video_id)
    assert review["moderator_id"] == mod_1_id
    assert review["moderator"]["id"] == mod_1_id
    assert review["status"] == ModerationStatus.REJECT.value
    assert review["reject_reason"] == "Noi dung vi pham"

    video_db = await db_session.get(Video, video_id)
    await db_session.refresh(video_db)
    assert video_db.claimed_by_id is None
    assert video_db.claimed_at is None

    # Video đã có review -> không cho claim lại (409)
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers)
    ).status_code == 409

    # Lấy lịch sử kiểm duyệt -> 200, có 1 bản ghi
    res_history = await client.get(
        f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
        params={"page": 1, "page_size": 10},
        headers=mod_1_headers,
    )
    assert res_history.status_code == 200
    history = res_history.json()
    assert history["total"] == 1
    assert history["total_pages"] == 1
    assert history["items"][0]["id"] == review["id"]


@pytest.mark.asyncio
async def test_approve_moderation_review_publishes_video(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_1_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers)
    await set_video_status(db_session, video_id, VideoStatus.PENDING_REVIEW)

    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_headers)
    ).status_code == 200

    res_approve = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
        json={"status": ModerationStatus.APPROVE.value},
        headers=mod_headers,
    )
    assert res_approve.status_code == 201
    review = res_approve.json()
    assert review["status"] == ModerationStatus.APPROVE.value
    assert review["reject_reason"] is None

    video_db = await db_session.get(Video, video_id)
    await db_session.refresh(video_db)
    assert video_db.status == VideoStatus.PUBLISHED
    assert video_db.published_at is not None
    assert video_db.claimed_by_id is None
    assert video_db.claimed_at is None


@pytest.mark.asyncio
async def test_moderator_cannot_claim_or_review_own_video(
    client: AsyncClient, db_session: AsyncSession
):
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    mod_2_headers, mod_2_id = await register_and_login(client, db_session, MOD_2_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, mod_2_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, mod_1_headers, caption="Own mod video")
    await set_video_status(db_session, video_id, VideoStatus.PENDING_REVIEW)

    res_claim = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_1_headers
    )
    assert res_claim.status_code == 403
    assert "chính mình" in res_claim.json()["detail"]

    # Seed pre-existing self-claim to verify create_review also rejects self-review
    video_db = await db_session.get(Video, video_id)
    assert video_db is not None
    video_db.claimed_by_id = UUID(mod_1_id)
    video_db.claimed_at = datetime.now(timezone.utc)
    await db_session.commit()

    res_review = await client.post(
        f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
        json={"status": ModerationStatus.APPROVE.value},
        headers=mod_1_headers,
    )
    assert res_review.status_code == 403
    assert "chính mình" in res_review.json()["detail"]

    # Self-claim can still be released, and another moderator can claim & approve
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/release",
            headers=mod_1_headers,
        )
    ).status_code == 200
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{video_id}/claim", headers=mod_2_headers)
    ).status_code == 200
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{video_id}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value},
            headers=mod_2_headers,
        )
    ).status_code == 201
