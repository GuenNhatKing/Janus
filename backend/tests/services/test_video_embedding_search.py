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
    status: VideoStatus = VideoStatus.PUBLISHED,
    deleted_at: object = None,
) -> MagicMock:
    video = MagicMock(spec=Video)
    video.id = uuid4()
    video.caption = caption
    video.description = description
    video.status = status
    video.deleted_at = deleted_at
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
async def test_encode_query_via_external_api_and_fallbacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = VideoEmbeddingService(AsyncMock(spec=AsyncSession))

    # 1. Chưa cấu hình API ngoài -> trả về None ngay, không gọi HTTP hay nạp model local
    monkeypatch.setattr(settings, "embedding_api_base_url", "")
    monkeypatch.setattr(settings, "embedding_api_key", "")
    assert await service.encode_query("cat video") is None

    # 2. Cấu hình OpenAI-compatible API -> POST /embeddings
    monkeypatch.setattr(
        settings,
        "embedding_api_base_url",
        "https://api.cloudflare.com/client/v4/accounts/acc123/ai/v1/",
    )
    monkeypatch.setattr(settings, "embedding_api_key", "cf-secret-token")
    monkeypatch.setattr(settings, "embedding_api_model", "@cf/baai/bge-m3")
    monkeypatch.setattr(settings, "embedding_api_timeout_seconds", 4.5)

    expected_vec = [0.25] * video_embedding_services.EMBEDDING_VECTOR_DIM
    captured_call: dict[str, object] = {}

    class _FakeResponse:
        def __init__(self, payload: object, should_fail: bool = False) -> None:
            self._payload = payload
            self._should_fail = should_fail

        def raise_for_status(self) -> None:
            if self._should_fail:
                raise RuntimeError("upstream 503")

        def json(self) -> object:
            return self._payload

    class _FakeHttpClient:
        is_closed = False

        def __init__(self, response: _FakeResponse) -> None:
            self._response = response

        async def post(self, url: str, **kwargs: object) -> _FakeResponse:
            captured_call["url"] = url
            captured_call.update(kwargs)
            return self._response

    monkeypatch.setattr(
        video_embedding_services,
        "_get_http_client",
        lambda: _FakeHttpClient(
            _FakeResponse({"data": [{"embedding": expected_vec, "index": 0}]})
        ),
    )

    result = await service.encode_query("Xin chào")
    assert result == expected_vec
    assert (
        captured_call["url"]
        == "https://api.cloudflare.com/client/v4/accounts/acc123/ai/v1/embeddings"
    )
    assert captured_call["headers"] == {"Authorization": "Bearer cf-secret-token"}
    assert captured_call["json"] == {
        "model": "@cf/baai/bge-m3",
        "input": ["Xin chào"],
    }
    assert captured_call["timeout"] == 4.5

    # 3. Vector trả về sai số chiều (!= 1024) -> fallback về None
    monkeypatch.setattr(
        video_embedding_services,
        "_get_http_client",
        lambda: _FakeHttpClient(
            _FakeResponse({"data": [{"embedding": [0.1, 0.2, 0.3]}]})
        ),
    )
    assert await service.encode_query("Xin chào") is None

    # 4. API ngoài lỗi HTTP / timeout -> fallback về None
    monkeypatch.setattr(
        video_embedding_services,
        "_get_http_client",
        lambda: _FakeHttpClient(_FakeResponse({}, should_fail=True)),
    )
    assert await service.encode_query("Xin chào") is None


@pytest.mark.asyncio
async def test_sync_video_upserts_new_and_model_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = AsyncMock(spec=AsyncSession)
    service = VideoEmbeddingService(db)

    new_video = _make_video(caption="New", description=None)
    old_model_video = _make_video(caption="OldModel", description=None)
    old_model_hash = hashlib.sha256(b"Caption: OldModel").hexdigest()

    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()

    captured_texts: list[str] = []

    def _fake_encode_corpus(texts: list[str]) -> list[list[float]]:
        captured_texts.extend(texts)
        return [[float(len(captured_texts))]]

    monkeypatch.setattr(
        video_embedding_services,
        "_encode_corpus",
        _fake_encode_corpus,
    )

    service.video_repo.get_embedding_source = AsyncMock(
        return_value=(new_video, ["cats", "funny"], None, None)
    )
    assert await service.sync_video(new_video.id) is True

    service.video_repo.get_embedding_source = AsyncMock(
        return_value=(old_model_video, [], old_model_hash, "other/model")
    )
    assert await service.sync_video(old_model_video.id) is True

    assert captured_texts == [
        "Caption: New\nTopics: cats, funny",
        "Caption: OldModel",
    ]
    service.embedding_repo.delete_by_video_ids.assert_not_awaited()
    assert service.embedding_repo.upsert_many.await_count == 2
    assert db.commit.await_count == 2
    db.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_video_noop_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = AsyncMock(spec=AsyncSession)
    service = VideoEmbeddingService(db)

    video = _make_video(caption="Steady")
    content_hash = hashlib.sha256(b"Caption: Steady").hexdigest()

    service.video_repo.get_embedding_source = AsyncMock(
        return_value=(video, [], content_hash, settings.embedding_model_name)
    )
    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()

    encode_called = False

    def _fake_encode(texts: list[str]) -> list[list[float]]:
        nonlocal encode_called
        encode_called = True
        return []

    monkeypatch.setattr(video_embedding_services, "_encode_corpus", _fake_encode)

    assert await service.sync_video(video.id) is False
    assert not encode_called
    service.embedding_repo.upsert_many.assert_not_awaited()
    service.embedding_repo.delete_by_video_ids.assert_not_awaited()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_sync_video_deletes_stale_and_rolls_back_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = AsyncMock(spec=AsyncSession)
    service = VideoEmbeddingService(db)
    service.embedding_repo.upsert_many = AsyncMock()
    service.embedding_repo.delete_by_video_ids = AsyncMock()
    monkeypatch.setattr(video_embedding_services, "_encode_corpus", lambda _: [[1.0]])

    # Video rỗng text đang có embedding cũ -> xóa embedding
    stale_video = _make_video(caption="   ", description="")
    service.video_repo.get_embedding_source = AsyncMock(
        return_value=(stale_video, [], "oldhash", settings.embedding_model_name)
    )
    assert await service.sync_video(stale_video.id) is True
    service.embedding_repo.delete_by_video_ids.assert_awaited_once_with(
        [stale_video.id]
    )
    db.commit.assert_awaited_once()

    # Lỗi DB khi xóa -> rollback đúng chuẩn
    db.commit = AsyncMock(side_effect=RuntimeError("db failure"))
    missing_id = uuid4()
    service.video_repo.get_embedding_source = AsyncMock(return_value=None)
    with pytest.raises(RuntimeError, match="db failure"):
        await service.sync_video(missing_id)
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
    async def _boom(query: str) -> list[float] | None:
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


@pytest.mark.asyncio
async def test_lifespan_manages_redis_and_closes_embedding_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main as app_main

    fake_pool = MagicMock()
    fake_pool.disconnect = AsyncMock()
    fake_redis_client = MagicMock()
    close_http = AsyncMock()

    monkeypatch.setattr(
        app_main.redis.ConnectionPool,
        "from_url",
        lambda *args, **kwargs: fake_pool,
    )
    monkeypatch.setattr(
        app_main.redis,
        "Redis",
        lambda connection_pool: fake_redis_client,
    )
    monkeypatch.setattr(app_main, "close_embedding_http_client", close_http)

    async with app_main.lifespan(app_main.app):
        assert app_main.app.state.redis_client is fake_redis_client
        assert not hasattr(app_main, "preload_embedding_model")

    close_http.assert_awaited_once_with()
    fake_pool.disconnect.assert_awaited_once()
