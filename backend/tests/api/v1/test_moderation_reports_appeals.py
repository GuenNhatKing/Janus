from uuid import UUID, uuid4

import pytest
from helpers import (
    MOD_APPEAL_PREFIX,
    MOD_REPORT_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
    set_video_status,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AppealStatus,
    ModerationStatus,
    ReportStatus,
    UserModerationActionType,
    UserRole,
    VideoStatus,
    VideoViolationType,
)
from app.models.moderation_review import ModerationReview
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
REPORTER_1_DATA = make_user_data("reporter1", "reporter1@example.com", "Reporter One")
REPORTER_2_DATA = make_user_data("reporter2", "reporter2@example.com", "Reporter Two")
MOD_1_DATA = make_user_data("modone", "mod1@example.com", "Mod One")
MOD_2_DATA = make_user_data("modtwo", "mod2@example.com", "Mod Two")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")


@pytest.mark.asyncio
async def test_moderation_reports_and_appeals_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_1_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    pub_id = await create_video_id(client, owner_headers, caption="Published Video")
    rej_id = await create_video_id(client, owner_headers, caption="Rejected Video")
    await set_video_status(db_session, pub_id, VideoStatus.PUBLISHED)
    await set_video_status(db_session, rej_id, VideoStatus.REJECTED)

    report_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_id}/reports",
            json={"violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value},
            headers=reporter_headers,
        )
    ).json()["id"]
    appeal_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{rej_id}/appeals",
            json={"detail": "Khieu nai video"},
            headers=owner_headers,
        )
    ).json()["id"]

    # Chưa đăng nhập -> 401
    assert (await client.get(MOD_REPORT_PREFIX)).status_code == 401
    assert (await client.get(f"{MOD_REPORT_PREFIX}/{report_id}")).status_code == 401
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_id}", json={"status": "RESOLVED"}
        )
    ).status_code == 401
    assert (await client.get(MOD_APPEAL_PREFIX)).status_code == 401
    assert (await client.get(f"{MOD_APPEAL_PREFIX}/{appeal_id}")).status_code == 401
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_id}", json={"status": "APPROVED"}
        )
    ).status_code == 401

    # USER thường bị chặn toàn bộ -> 403
    assert (
        await client.get(MOD_REPORT_PREFIX, headers=owner_headers)
    ).status_code == 403
    assert (
        await client.get(f"{MOD_REPORT_PREFIX}/{report_id}", headers=owner_headers)
    ).status_code == 403
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_id}",
            json={"status": "RESOLVED"},
            headers=owner_headers,
        )
    ).status_code == 403
    assert (
        await client.get(MOD_APPEAL_PREFIX, headers=owner_headers)
    ).status_code == 403
    assert (
        await client.get(f"{MOD_APPEAL_PREFIX}/{appeal_id}", headers=owner_headers)
    ).status_code == 403
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_id}",
            json={"status": "APPROVED"},
            headers=owner_headers,
        )
    ).status_code == 403

    # ADMIN và SUPER_ADMIN: chỉ được xem (GET -> 200), không được xử lý (PATCH -> 403)
    for headers in (admin_headers, super_headers):
        assert (await client.get(MOD_REPORT_PREFIX, headers=headers)).status_code == 200
        assert (
            await client.get(f"{MOD_REPORT_PREFIX}/{report_id}", headers=headers)
        ).status_code == 200
        assert (await client.get(MOD_APPEAL_PREFIX, headers=headers)).status_code == 200
        assert (
            await client.get(f"{MOD_APPEAL_PREFIX}/{appeal_id}", headers=headers)
        ).status_code == 200

        assert (
            await client.patch(
                f"{MOD_REPORT_PREFIX}/{report_id}",
                json={"status": "RESOLVED"},
                headers=headers,
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"{MOD_APPEAL_PREFIX}/{appeal_id}",
                json={"status": "APPROVED"},
                headers=headers,
            )
        ).status_code == 403


@pytest.mark.asyncio
async def test_moderation_reports_list_detail_and_update(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    rep_1_headers, rep_1_id = await register_and_login(
        client, db_session, REPORTER_1_DATA
    )
    rep_2_headers, _ = await register_and_login(client, db_session, REPORTER_2_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_1_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    vid_1 = await create_video_id(client, owner_headers, caption="Video 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Video 2")
    await set_video_status(db_session, vid_1, VideoStatus.PUBLISHED)
    await set_video_status(db_session, vid_2, VideoStatus.PUBLISHED)

    report_1_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/reports",
            json={
                "violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value,
                "detail": "Vi pham ban quyen",
            },
            headers=rep_1_headers,
        )
    ).json()["id"]
    report_2_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_2}/reports",
            json={
                "violation_type": VideoViolationType.FAKE_NEWS_OR_MISINFORMATION.value,
                "detail": "Tin gia",
            },
            headers=rep_2_headers,
        )
    ).json()["id"]

    # Mặc định status=OPEN trả về đủ 2 report
    res_all = await client.get(MOD_REPORT_PREFIX, headers=mod_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 2
    assert {r["id"] for r in res_all.json()["items"]} == {report_1_id, report_2_id}

    # Filter theo violation_type, video_id, reporter_id
    res_filter = await client.get(
        MOD_REPORT_PREFIX,
        params={
            "violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value,
            "video_id": str(vid_1),
            "reporter_id": rep_1_id,
        },
        headers=mod_headers,
    )
    assert res_filter.status_code == 200
    assert [r["id"] for r in res_filter.json()["items"]] == [report_1_id]

    # Phân trang & validation query params
    res_page = await client.get(
        MOD_REPORT_PREFIX, params={"page": 1, "page_size": 1}, headers=mod_headers
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

    assert (
        await client.get(MOD_REPORT_PREFIX, params={"page": 0}, headers=mod_headers)
    ).status_code == 422
    assert (
        await client.get(
            MOD_REPORT_PREFIX, params={"page_size": 101}, headers=mod_headers
        )
    ).status_code == 422

    # Chi tiết report -> 200, có đầy đủ video, owner và reporter
    res_detail = await client.get(
        f"{MOD_REPORT_PREFIX}/{report_1_id}", headers=mod_headers
    )
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert detail["id"] == report_1_id
    assert detail["reporter"]["id"] == rep_1_id
    assert detail["video"]["id"] == str(vid_1)
    assert detail["video"]["owner"]["id"] == owner_id

    # Report không tồn tại -> 404
    assert (
        await client.get(f"{MOD_REPORT_PREFIX}/{uuid4()}", headers=mod_headers)
    ).status_code == 404
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{uuid4()}",
            json={"status": "RESOLVED"},
            headers=mod_headers,
        )
    ).status_code == 404

    # Validation lỗi: status không nằm trong Literal["RESOLVED", "DISMISSED"] hoặc field thừa -> 422
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_1_id}",
            json={"status": "OPEN"},
            headers=mod_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_1_id}",
            json={"status": "RESOLVED", "extra": True},
            headers=mod_headers,
        )
    ).status_code == 422

    # Cập nhật trạng thái thành RESOLVED -> 200 và đồng thời chuyển video sang REJECTED
    res_update = await client.patch(
        f"{MOD_REPORT_PREFIX}/{report_1_id}",
        json={"status": ReportStatus.RESOLVED.value},
        headers=mod_headers,
    )
    assert res_update.status_code == 200
    assert res_update.json()["status"] == ReportStatus.RESOLVED.value
    vid_1_db = await db_session.get(Video, vid_1)
    await db_session.refresh(vid_1_db)
    assert vid_1_db.status == VideoStatus.REJECTED

    reviews_1 = (
        (
            await db_session.execute(
                select(ModerationReview).where(ModerationReview.video_id == vid_1)
            )
        )
        .scalars()
        .all()
    )
    assert len(reviews_1) == 1
    assert reviews_1[0].status == ModerationStatus.REJECT
    assert reviews_1[0].moderator_id == UUID(mod_id)

    actions_1 = (
        (
            await db_session.execute(
                select(UserModerationAction).where(
                    UserModerationAction.video_id == vid_1,
                    UserModerationAction.action_type
                    == UserModerationActionType.VIDEO_REJECTED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(actions_1) == 1

    # Cập nhật report_2 thành DISMISSED -> 200 và giữ nguyên video PUBLISHED
    res_dismiss = await client.patch(
        f"{MOD_REPORT_PREFIX}/{report_2_id}",
        json={"status": ReportStatus.DISMISSED.value},
        headers=mod_headers,
    )
    assert res_dismiss.status_code == 200
    assert res_dismiss.json()["status"] == ReportStatus.DISMISSED.value
    vid_2_db = await db_session.get(Video, vid_2)
    await db_session.refresh(vid_2_db)
    assert vid_2_db.status == VideoStatus.PUBLISHED

    # Report đã xử lý rồi -> cập nhật lại nhận 409
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_1_id}",
            json={"status": ReportStatus.DISMISSED.value},
            headers=mod_headers,
        )
    ).status_code == 409

    # Lọc theo status=RESOLVED -> chỉ trả về report_1
    res_resolved = await client.get(
        MOD_REPORT_PREFIX,
        params={"status": ReportStatus.RESOLVED.value},
        headers=mod_headers,
    )
    assert res_resolved.status_code == 200
    assert [r["id"] for r in res_resolved.json()["items"]] == [report_1_id]


@pytest.mark.asyncio
async def test_moderation_appeals_list_detail_and_decision(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    mod_2_headers, mod_2_id = await register_and_login(client, db_session, MOD_2_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, mod_2_id, UserRole.MODERATOR)

    vid_1 = await create_video_id(client, owner_headers, caption="Rejected 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Rejected 2")
    await set_video_status(db_session, vid_1, VideoStatus.REJECTED)
    await set_video_status(db_session, vid_2, VideoStatus.REJECTED)

    # Giả lập Mod 1 là người đã từ chối vid_1 trước đó
    db_session.add(
        ModerationReview(
            video_id=vid_1,
            moderator_id=UUID(mod_1_id),
            status=ModerationStatus.REJECT,
            reject_reason="Vi pham chinh sach",
        )
    )
    await db_session.commit()

    appeal_1_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/appeals",
            json={"detail": "Khieu nai video 1"},
            headers=owner_headers,
        )
    ).json()["id"]
    appeal_2_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_2}/appeals",
            json={"detail": "Khieu nai video 2"},
            headers=owner_headers,
        )
    ).json()["id"]

    # Mặc định status=OPEN trả về đủ 2 appeal
    res_all = await client.get(MOD_APPEAL_PREFIX, headers=mod_1_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 2
    assert {a["id"] for a in res_all.json()["items"]} == {appeal_1_id, appeal_2_id}

    # Filter theo video_id, appellant_id & phân trang
    res_filter = await client.get(
        MOD_APPEAL_PREFIX,
        params={"video_id": str(vid_1), "appellant_id": owner_id},
        headers=mod_1_headers,
    )
    assert res_filter.status_code == 200
    assert [a["id"] for a in res_filter.json()["items"]] == [appeal_1_id]

    res_page = await client.get(
        MOD_APPEAL_PREFIX, params={"page": 1, "page_size": 1}, headers=mod_1_headers
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

    # Chi tiết appeal -> 200
    res_detail = await client.get(
        f"{MOD_APPEAL_PREFIX}/{appeal_1_id}", headers=mod_1_headers
    )
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert detail["id"] == appeal_1_id
    assert detail["appellant"]["id"] == owner_id
    assert detail["video"]["id"] == str(vid_1)
    assert detail["moderator"] is None
    assert detail["decided_at"] is None

    # Appeal không tồn tại -> 404
    assert (
        await client.get(f"{MOD_APPEAL_PREFIX}/{uuid4()}", headers=mod_1_headers)
    ).status_code == 404
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{uuid4()}",
            json={"status": "APPROVED"},
            headers=mod_1_headers,
        )
    ).status_code == 404

    # Validation lỗi: status sai, decision_reason toàn khoảng trắng hoặc field thừa -> 422
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
            json={"status": "OPEN"},
            headers=mod_2_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
            json={"status": "APPROVED", "decision_reason": "   "},
            headers=mod_2_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
            json={"status": "APPROVED", "extra": True},
            headers=mod_2_headers,
        )
    ).status_code == 422

    # Mod 1 tự xử lý khiếu nại cho video do chính mình từ chối -> 403
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
            json={"status": "APPROVED", "decision_reason": "Tu duyet lai"},
            headers=mod_1_headers,
        )
    ).status_code == 403

    # Mod 2 chấp nhận khiếu nại appeal_1 -> 200 & chuyển video sang PUBLISHED
    res_decide = await client.patch(
        f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
        json={
            "status": AppealStatus.APPROVED.value,
            "decision_reason": "  Da xem xet lai, hop le  ",
        },
        headers=mod_2_headers,
    )
    assert res_decide.status_code == 200
    decided = res_decide.json()
    assert decided["status"] == AppealStatus.APPROVED.value
    assert decided["moderator_id"] == mod_2_id
    assert decided["moderator"]["id"] == mod_2_id
    assert decided["decision_reason"] == "Da xem xet lai, hop le"
    assert decided["decided_at"] is not None

    vid_1_db = await db_session.get(Video, vid_1)
    await db_session.refresh(vid_1_db)
    assert vid_1_db.status == VideoStatus.PUBLISHED
    assert vid_1_db.published_at is not None

    # Mod 2 từ chối khiếu nại appeal_2 -> 200 & giữ nguyên video REJECTED
    res_reject = await client.patch(
        f"{MOD_APPEAL_PREFIX}/{appeal_2_id}",
        json={
            "status": AppealStatus.REJECTED.value,
            "decision_reason": "Khong du can cu",
        },
        headers=mod_2_headers,
    )
    assert res_reject.status_code == 200
    assert res_reject.json()["status"] == AppealStatus.REJECTED.value
    vid_2_db = await db_session.get(Video, vid_2)
    await db_session.refresh(vid_2_db)
    assert vid_2_db.status == VideoStatus.REJECTED

    # Appeal đã quyết định rồi -> xử lý lại nhận 409
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_1_id}",
            json={"status": AppealStatus.REJECTED.value},
            headers=mod_2_headers,
        )
    ).status_code == 409

    # Lọc theo status=APPROVED và moderator_id=mod_2_id -> trả về appeal_1
    res_approved = await client.get(
        MOD_APPEAL_PREFIX,
        params={
            "status": AppealStatus.APPROVED.value,
            "moderator_id": mod_2_id,
        },
        headers=mod_1_headers,
    )
    assert res_approved.status_code == 200
    assert [a["id"] for a in res_approved.json()["items"]] == [appeal_1_id]


@pytest.mark.asyncio
async def test_grouped_moderation_reports_and_bulk_update(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    rep_1_headers, _ = await register_and_login(client, db_session, REPORTER_1_DATA)
    rep_2_headers, _ = await register_and_login(client, db_session, REPORTER_2_DATA)
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    vid_1 = await create_video_id(client, owner_headers, caption="Grouped Video 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Grouped Video 2")
    await set_video_status(db_session, vid_1, VideoStatus.PUBLISHED)
    await set_video_status(db_session, vid_2, VideoStatus.PUBLISHED)

    # Video 1 có 2 báo cáo khác loại; Video 2 có 1 báo cáo
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/reports",
            json={
                "violation_type": VideoViolationType.SEXUAL_OR_NUDITY.value,
                "detail": "Bao cao 1",
            },
            headers=rep_1_headers,
        )
    ).status_code == 201
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/reports",
            json={
                "violation_type": VideoViolationType.VIOLENCE_OR_GRAPHIC.value,
                "detail": "Bao cao 2",
            },
            headers=rep_2_headers,
        )
    ).status_code == 201
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_2}/reports",
            json={
                "violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value,
                "detail": "Bao cao 3",
            },
            headers=rep_1_headers,
        )
    ).status_code == 201

    grouped_url = f"{MOD_REPORT_PREFIX}/videos"

    # Auth & permissions
    assert (await client.get(grouped_url)).status_code == 401
    assert (
        await client.get(grouped_url, headers=owner_headers)
    ).status_code == 403
    assert (
        await client.get(grouped_url, headers=admin_headers)
    ).status_code == 200
    assert (
        await client.patch(
            f"{grouped_url}/{vid_1}",
            json={"status": ReportStatus.RESOLVED.value},
            headers=admin_headers,
        )
    ).status_code == 403

    # Gom đúng 2 nhóm video (vid_1 có 2 report, vid_2 có 1 report)
    res_all = await client.get(grouped_url, headers=mod_1_headers)
    assert res_all.status_code == 200
    body = res_all.json()
    assert body["total"] == 2
    by_video = {item["video"]["id"]: item for item in body["items"]}
    assert by_video[str(vid_1)]["report_count"] == 2
    assert len(by_video[str(vid_1)]["reports"]) == 2
    assert by_video[str(vid_2)]["report_count"] == 1

    # Phân trang theo số video
    res_page = await client.get(
        grouped_url, params={"page": 1, "page_size": 1}, headers=mod_1_headers
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

    # Filter theo violation_type
    res_filter = await client.get(
        grouped_url,
        params={"violation_type": VideoViolationType.SEXUAL_OR_NUDITY.value},
        headers=mod_1_headers,
    )
    assert res_filter.status_code == 200
    assert res_filter.json()["total"] == 1
    assert res_filter.json()["items"][0]["video"]["id"] == str(vid_1)
    assert res_filter.json()["items"][0]["report_count"] == 1

    # Bulk DISMISSED vid_2 -> giữ nguyên PUBLISHED
    res_bulk_dismiss = await client.patch(
        f"{grouped_url}/{vid_2}",
        json={"status": ReportStatus.DISMISSED.value},
        headers=mod_1_headers,
    )
    assert res_bulk_dismiss.status_code == 200
    assert res_bulk_dismiss.json() == {
        "video_id": str(vid_2),
        "status": ReportStatus.DISMISSED.value,
        "updated_count": 1,
        "video_status": VideoStatus.PUBLISHED.value,
    }

    # Bulk RESOLVED vid_1 -> cập nhật cả 2 báo cáo và chuyển video sang REJECTED
    res_bulk_resolve = await client.patch(
        f"{grouped_url}/{vid_1}",
        json={"status": ReportStatus.RESOLVED.value},
        headers=mod_1_headers,
    )
    assert res_bulk_resolve.status_code == 200
    assert res_bulk_resolve.json() == {
        "video_id": str(vid_1),
        "status": ReportStatus.RESOLVED.value,
        "updated_count": 2,
        "video_status": VideoStatus.REJECTED.value,
    }

    # Gọi lại lần 2 khi không còn báo cáo OPEN -> 409
    assert (
        await client.patch(
            f"{grouped_url}/{vid_1}",
            json={"status": ReportStatus.DISMISSED.value},
            headers=mod_1_headers,
        )
    ).status_code == 409

    # Không tồn tại video -> 404
    assert (
        await client.patch(
            f"{grouped_url}/{uuid4()}",
            json={"status": ReportStatus.DISMISSED.value},
            headers=mod_1_headers,
        )
    ).status_code == 404

    # Lọc status=RESOLVED trả về đúng vid_1 với đủ 2 báo cáo
    res_resolved = await client.get(
        grouped_url,
        params={"status": ReportStatus.RESOLVED.value},
        headers=mod_1_headers,
    )
    assert res_resolved.status_code == 200
    assert res_resolved.json()["total"] == 1
    assert res_resolved.json()["items"][0]["video"]["id"] == str(vid_1)
    assert res_resolved.json()["items"][0]["report_count"] == 2
    assert res_resolved.json()["items"][0]["video"]["status"] == VideoStatus.REJECTED.value

    # Chủ video khiếu nại được và Mod 1 (người đã gỡ qua report) bị chặn tự duyệt lại (403)
    appeal_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/appeals",
            json={"detail": "Toi khieu nai video 1"},
            headers=owner_headers,
        )
    ).json()["id"]
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_id}",
            json={"status": AppealStatus.APPROVED.value},
            headers=mod_1_headers,
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_moderator_cannot_handle_reports_or_appeals_on_own_video(
    client: AsyncClient, db_session: AsyncSession
):
    mod_1_headers, mod_1_id = await register_and_login(client, db_session, MOD_1_DATA)
    mod_2_headers, mod_2_id = await register_and_login(client, db_session, MOD_2_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_1_DATA)
    await set_user_role(db_session, mod_1_id, UserRole.MODERATOR)
    await set_user_role(db_session, mod_2_id, UserRole.MODERATOR)

    pub_id = await create_video_id(client, mod_1_headers, caption="Mod Own Published")
    rej_id = await create_video_id(client, mod_1_headers, caption="Mod Own Rejected")
    await set_video_status(db_session, pub_id, VideoStatus.PUBLISHED)
    await set_video_status(db_session, rej_id, VideoStatus.REJECTED)

    report_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_id}/reports",
            json={"violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value},
            headers=reporter_headers,
        )
    ).json()["id"]
    appeal_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{rej_id}/appeals",
            json={"detail": "Toi khieu nai video cua minh"},
            headers=mod_1_headers,
        )
    ).json()["id"]

    for decision in (ReportStatus.RESOLVED.value, ReportStatus.DISMISSED.value):
        res_single = await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_id}",
            json={"status": decision},
            headers=mod_1_headers,
        )
        assert res_single.status_code == 403
        res_bulk = await client.patch(
            f"{MOD_REPORT_PREFIX}/videos/{pub_id}",
            json={"status": decision},
            headers=mod_1_headers,
        )
        assert res_bulk.status_code == 403

    for decision in (AppealStatus.APPROVED.value, AppealStatus.REJECTED.value):
        res_appeal = await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_id}",
            json={"status": decision},
            headers=mod_1_headers,
        )
        assert res_appeal.status_code == 403

    # Another moderator can still handle both normally
    assert (
        await client.patch(
            f"{MOD_REPORT_PREFIX}/{report_id}",
            json={"status": ReportStatus.DISMISSED.value},
            headers=mod_2_headers,
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"{MOD_APPEAL_PREFIX}/{appeal_id}",
            json={"status": AppealStatus.APPROVED.value},
            headers=mod_2_headers,
        )
    ).status_code == 200
