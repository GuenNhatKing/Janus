import hashlib
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.models.video import Video
from app.repositories.base import Page
from app.services import video_embedding_services
from app.services.video_embedding_services import VideoEmbeddingService
from app.services.video_services import VideoService


def _make_video(
    *,
    caption: str | None = None,
    description: str | None = None,
) -> MagicMock:
    video = MagicMock(spec=Video)
    video.id = uuid4()
    video.caption = caption
    video.description = description
    return video


async def _create_published_video(
    db_session: AsyncSession,
    *,
    caption: str,
    description: str | None = None,
    suffix: str = "1",
) -> Video:
    user = User(
        email=f"emb{suffix}@example.com",
        username=f"embuser{suffix}",
        display_name=f"Emb User {suffix}",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    video = Video(
        owner_id=user.id,
        caption=caption,
        description=description,
        status=VideoStatus.PUBLISHED,
        visibility=VideoVisibility.PUBLIC,
        storage_path=f"raw/emb-{suffix}/source.mp4",
        mime_type="video/mp4",
        hls_master_path=f"hls/emb-{suffix}/master.m3u8",
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)
    return video


def test_build_embedding_text_formats_and_skips_empty_fields():
    assert (
        VideoEmbeddingService._build_embedding_text(
            "  My Caption  ",
            "  My Description ",
            ["music", "dance"],
        )
        == "Caption: My Caption\nDescription: My Description\nTopics: music, dance"
    )
    assert (
        VideoEmbeddingService._build_embedding_text("   ", None, [])
        == ""
    )
    assert (
        VideoEmbeddingService._build_embedding_text(None, "Only desc", [])
        == "Description: Only desc"
    )


@pytest.mark.asyncio
async def test_encode_query_success_and_fallback(monkeypatch: pytest.MonkeyPatch):
    service = VideoEmbeddingService(AsyncMock(spec=AsyncSession))

    monkeypatch.setattr(
        video_embedding_services,
        "_encode_query",
        lambda query: [0.1, 0.2, 0.3],
    )
    assert await service.encode_query("cat video") == [0.1, 0.2, 0.3]

    def _boom(query: str) -> list[float]:
        raise RuntimeError("model load failed")

    monkeypatch.setattr(video_embedding_services, "_encode_query", _boom)
    assert await service.encode_query("cat video") is None


@pytest.mark.asyncio
async def test_sync_published_videos_upserts_changed_and_skips_unchanged(
    monkeypatch: pytest.MonkeyPatch,
):
    db = AsyncMock(spec=AsyncSession)
    service = VideoEmbeddingService(db)

    unchanged_video = _make_video(caption="Same", description="Desc")
    unchanged_text = "Caption: Same\nDescription: Desc"
    unchanged_hash = hashlib.sha256(unchanged_text.encode("utf-8")).hexdigest()

    new_video = _make_video(caption="New", description=None)
    model_changed_video = _make_video(caption="OldModel", description=None)
    old_model_text = "Caption: OldModel"
    old_model_hash = hashlib.sha256(old_model_text.encode("utf-8")).hexdigest()

    service.video_repo.get_embedding_sources = AsyncMock(
        return_value=[
            (unchanged_video, None, unchanged_hash, settings.embedding_model_name),
            (new_video, "cats", None, None),
            (new_video, "funny", None, None),
            (model_changed_video, None, old_model_hash, "other/model"),
        ]
    )
    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()

    captured_texts: list[str] = []

    def _fake_encode_corpus(texts: list[str]) -> list[list[float]]:
        captured_texts.extend(texts)
        return [[float(idx)] for idx, _ in enumerate(texts)]

    monkeypatch.setattr(
        video_embedding_services,
        "_encode_corpus",
        _fake_encode_corpus,
    )

    updated_count = await service.sync_published_videos()

    assert updated_count == 2
    assert captured_texts == [
        "Caption: New\nTopics: cats, funny",
        "Caption: OldModel",
    ]
    service.embedding_repo.delete_by_video_ids.assert_awaited_once_with([])
    upserted_records = service.embedding_repo.upsert_many.call_args.args[0]
    assert [r["video_id"] for r in upserted_records] == [
        new_video.id,
        model_changed_video.id,
    ]
    assert all(
        r["model_name"] == settings.embedding_model_name for r in upserted_records
    )
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_published_videos_noop_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch,
):
    db = AsyncMock(spec=AsyncSession)
    service = VideoEmbeddingService(db)

    video = _make_video(caption="Steady")
    content_hash = hashlib.sha256(b"Caption: Steady").hexdigest()

    service.video_repo.get_embedding_sources = AsyncMock(
        return_value=[(video, None, content_hash, settings.embedding_model_name)]
    )
    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()

    encode_called = False

    def _fake_encode(texts: list[str]) -> list[list[float]]:
        nonlocal encode_called
        encode_called = True
        return []

    monkeypatch.setattr(video_embedding_services, "_encode_corpus", _fake_encode)

    assert await service.sync_published_videos() == 0
    assert not encode_called
    service.embedding_repo.upsert_many.assert_not_awaited()
    service.embedding_repo.delete_by_video_ids.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_published_videos_deletes_stale_and_rolls_back_on_error(
    monkeypatch: pytest.MonkeyPatch,
):
    db = AsyncMock(spec=AsyncSession)
    db.commit = AsyncMock(side_effect=RuntimeError("db failure"))
    service = VideoEmbeddingService(db)

    stale_video = _make_video(caption="   ", description="")
    service.video_repo.get_embedding_sources = AsyncMock(
        return_value=[(stale_video, None, "oldhash", settings.embedding_model_name)]
    )
    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()
    monkeypatch.setattr(video_embedding_services, "_encode_corpus", lambda _: [])

    with pytest.raises(RuntimeError, match="db failure"):
        await service.sync_published_videos()

    service.embedding_repo.delete_by_video_ids.assert_awaited_once_with(
        [stale_video.id]
    )
    service.embedding_repo.upsert_many.assert_awaited_once_with([])
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_videos_search_modes_and_fallback(
    db_session: AsyncSession, fake_storage
):
    matching_video = await _create_published_video(
        db_session,
        caption="Cute cat playing piano",
        suffix="cat",
    )
    await _create_published_video(
        db_session,
        caption="Dog running in park",
        suffix="dog",
    )

    service = VideoService(db_session, fake_storage)
    service.embedding_service.encode_query = AsyncMock(return_value=[0.5, 0.5])
    service.video_repo.get_with_hybrid_search = AsyncMock(
        return_value=Page(
            items=[matching_video],
            total=1,
            page=1,
            page_size=10,
            total_pages=1,
        )
    )

    # keyword mode (default) does not call encode_query or hybrid search
    kw_page = await service.list_videos(
        current_user=None,
        page=1,
        page_size=10,
        search="cat",
        status=None,
        visibility=None,
        owner_id=None,
    )
    assert [v.id for v in kw_page.items] == [matching_video.id]
    service.embedding_service.encode_query.assert_not_awaited()
    service.video_repo.get_with_hybrid_search.assert_not_awaited()

    # hybrid mode uses encode_query + get_with_hybrid_search
    hy_page = await service.list_videos(
        current_user=None,
        page=1,
        page_size=10,
        search="piano",
        status=None,
        visibility=None,
        owner_id=None,
        search_mode="hybrid",
    )
    assert [v.id for v in hy_page.items] == [matching_video.id]
    service.embedding_service.encode_query.assert_awaited_once_with("piano")
    service.video_repo.get_with_hybrid_search.assert_awaited_once()
    assert (
        service.video_repo.get_with_hybrid_search.await_args.kwargs[
            "max_cosine_distance"
        ]
        == video_embedding_services.settings.embedding_max_cosine_distance
    )

    # hybrid mode falls back to keyword search when encode_query returns None
    service.embedding_service.encode_query = AsyncMock(return_value=None)
    service.video_repo.get_with_hybrid_search.reset_mock()
    fallback_page = await service.list_videos(
        current_user=None,
        page=1,
        page_size=10,
        search="cat",
        status=None,
        visibility=None,
        owner_id=None,
        search_mode="hybrid",
    )
    assert [v.id for v in fallback_page.items] == [matching_video.id]
    service.embedding_service.encode_query.assert_awaited_once_with("cat")
    service.video_repo.get_with_hybrid_search.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_videos_api_search_mode_validation_and_hybrid(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    video = await _create_published_video(
        db_session,
        caption="Morning coffee routine",
        suffix="api",
    )

    invalid_res = await client.get("/api/v1/videos/", params={"search_mode": "fuzzy"})
    assert invalid_res.status_code == 422

    # Hybrid fallback when encoder raises -> still returns 200 via keyword match
    def _boom(query: str) -> list[float]:
        raise RuntimeError("encoder unavailable")

    monkeypatch.setattr(video_embedding_services, "_encode_query", _boom)
    fallback_res = await client.get(
        "/api/v1/videos/",
        params={"search": "coffee", "search_mode": "hybrid"},
    )
    assert fallback_res.status_code == 200
    body = fallback_res.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == str(video.id)
