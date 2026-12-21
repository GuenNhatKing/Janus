from datetime import datetime, timezone

import pytest
from helpers import (
    LABEL_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoStatus, VideoVisibility
from app.models.label import Label
from app.models.video import Video
from app.models.video_label import VideoLabel

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
OTHER_USER_DATA = make_user_data("otheruser", "other@example.com", "Other User")


@pytest.mark.asyncio
async def test_list_labels_search_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    labels = [
        Label(name="Music", slug="music", description="Songs and live concerts"),
        Label(name="Gaming", slug="gaming", description="Esports and gameplay"),
        Label(name="Cooking", slug="cooking-tips", description="Easy home recipes"),
    ]
    db_session.add_all(labels)
    await db_session.commit()

    # Phân trang & sắp xếp theo name tăng dần (Cooking -> Gaming -> Music)
    res_page_1 = await client.get(
        f"{LABEL_PREFIX}/", params={"page": 1, "page_size": 2}
    )
    assert res_page_1.status_code == 200
    body = res_page_1.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert body["total_pages"] == 2
    assert [item["slug"] for item in body["items"]] == ["cooking-tips", "gaming"]

    # Tìm kiếm không phân biệt hoa thường theo name, slug và description
    res_name = await client.get(f"{LABEL_PREFIX}/", params={"search": "MUSIC"})
    assert res_name.status_code == 200
    assert [item["slug"] for item in res_name.json()["items"]] == ["music"]

    res_slug = await client.get(f"{LABEL_PREFIX}/", params={"search": "tips"})
    assert res_slug.status_code == 200
    assert [item["slug"] for item in res_slug.json()["items"]] == ["cooking-tips"]

    res_desc = await client.get(f"{LABEL_PREFIX}/", params={"search": "esports"})
    assert res_desc.status_code == 200
    assert [item["slug"] for item in res_desc.json()["items"]] == ["gaming"]

    # Search chỉ gồm khoảng trắng -> bỏ qua, trả về đủ 3 nhãn
    res_blank = await client.get(f"{LABEL_PREFIX}/", params={"search": "   "})
    assert res_blank.status_code == 200
    assert res_blank.json()["total"] == 3

    # Query params không hợp lệ -> 422
    assert (await client.get(f"{LABEL_PREFIX}/", params={"page": 0})).status_code == 422
    assert (
        await client.get(f"{LABEL_PREFIX}/", params={"page_size": 101})
    ).status_code == 422


@pytest.mark.asyncio
async def test_get_label_by_slug(client: AsyncClient, db_session: AsyncSession):
    label = Label(name="Tech", slug="tech", description="Technology news")
    db_session.add(label)
    await db_session.commit()
    await db_session.refresh(label)

    # Nhãn tồn tại -> 200
    res_ok = await client.get(f"{LABEL_PREFIX}/tech")
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["id"] == str(label.id)
    assert body["name"] == "Tech"
    assert body["slug"] == "tech"
    assert body["description"] == "Technology news"

    # Nhãn không tồn tại -> 404
    assert (await client.get(f"{LABEL_PREFIX}/non-existent")).status_code == 404


@pytest.mark.asyncio
async def test_get_label_videos_pagination_and_visibility(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    other_headers, _ = await register_and_login(client, db_session, OTHER_USER_DATA)

    music_label = Label(name="Music", slug="music", description="Music videos")
    other_label = Label(name="Sports", slug="sports", description="Sports videos")
    db_session.add_all([music_label, other_label])
    await db_session.commit()
    await db_session.refresh(music_label)
    await db_session.refresh(other_label)

    pub_id = await create_video_id(client, owner_headers, caption="Public Music")
    priv_id = await create_video_id(
        client,
        owner_headers,
        caption="Private Music",
        visibility=VideoVisibility.PRIVATE.value,
    )
    deleted_id = await create_video_id(client, owner_headers, caption="Deleted Music")
    sports_id = await create_video_id(client, owner_headers, caption="Public Sports")

    for vid_id in (pub_id, deleted_id, sports_id):
        video = await db_session.get(Video, vid_id)
        video.status = VideoStatus.PUBLISHED
        video.published_at = datetime.now(timezone.utc)

    deleted_video = await db_session.get(Video, deleted_id)
    deleted_video.deleted_at = datetime.now(timezone.utc)

    db_session.add_all(
        [
            VideoLabel(video_id=pub_id, label_id=music_label.id),
            VideoLabel(video_id=priv_id, label_id=music_label.id),
            VideoLabel(video_id=deleted_id, label_id=music_label.id),
            VideoLabel(video_id=sports_id, label_id=other_label.id),
        ]
    )
    await db_session.commit()

    # Slug không tồn tại -> 404
    assert (await client.get(f"{LABEL_PREFIX}/unknown/videos")).status_code == 404

    # Khách chưa đăng nhập hoặc user khác chỉ thấy video PUBLIC + PUBLISHED thuộc nhãn
    res_guest = await client.get(f"{LABEL_PREFIX}/music/videos")
    assert res_guest.status_code == 200
    assert [v["id"] for v in res_guest.json()["items"]] == [str(pub_id)]

    res_other = await client.get(f"{LABEL_PREFIX}/music/videos", headers=other_headers)
    assert res_other.status_code == 200
    assert [v["id"] for v in res_other.json()["items"]] == [str(pub_id)]

    # Owner thấy cả video public lẫn private của mình (không thấy video đã xóa hoặc nhãn khác)
    res_owner = await client.get(f"{LABEL_PREFIX}/music/videos", headers=owner_headers)
    assert res_owner.status_code == 200
    assert res_owner.json()["total"] == 2
    assert {v["id"] for v in res_owner.json()["items"]} == {str(pub_id), str(priv_id)}

    # Phân trang -> 200
    res_page = await client.get(
        f"{LABEL_PREFIX}/music/videos",
        params={"page": 1, "page_size": 1},
        headers=owner_headers,
    )
    assert res_page.status_code == 200
    page_body = res_page.json()
    assert page_body["total"] == 2
    assert page_body["page"] == 1
    assert page_body["page_size"] == 1
    assert page_body["total_pages"] == 2
    assert len(page_body["items"]) == 1

    # Query params phân trang không hợp lệ -> 422
    assert (
        await client.get(f"{LABEL_PREFIX}/music/videos", params={"page": 0})
    ).status_code == 422
    assert (
        await client.get(f"{LABEL_PREFIX}/music/videos", params={"page_size": 101})
    ).status_code == 422
