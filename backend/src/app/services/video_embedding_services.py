import asyncio
import hashlib
import logging
from threading import Lock
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.enums import VideoStatus
from app.repositories.video import VideoRepository
from app.repositories.video_embedding import VideoEmbeddingRepository

logger = logging.getLogger(__name__)

EMBEDDING_MAX_LENGTH = 512
EMBEDDING_VECTOR_DIM = 1024

_model: Any | None = None
_model_lock = Lock()
_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient()
    return _http_client


async def close_embedding_http_client() -> None:
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


def _get_model() -> Any:
    global _model

    if _model is None:
        with _model_lock:
            if _model is None:
                from FlagEmbedding import BGEM3FlagModel

                _model = BGEM3FlagModel(
                    settings.embedding_model_name,
                    use_fp16=False,
                    devices="cpu",
                    pooling_method="cls",
                    cache_dir=settings.embedding_cache_dir,
                )

    return _model


def preload_embedding_model() -> None:
    _get_model()


async def _encode_query(query: str) -> list[float] | None:
    base_url = settings.embedding_api_base_url.strip()
    api_key = settings.embedding_api_key.strip()
    api_model = settings.embedding_api_model.strip()

    if not base_url or not api_key or not api_model:
        logger.warning(
            "External embedding API is not configured; falling back to keyword search"
        )
        return None

    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/embeddings"):
        endpoint = f"{endpoint}/embeddings"

    response = await _get_http_client().post(
        endpoint,
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": api_model,
            "input": [query],
        },
        timeout=settings.embedding_api_timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()
    raw_vector = payload["data"][0]["embedding"]
    if not isinstance(raw_vector, list):
        raise ValueError("Invalid embedding payload format")

    vector = [float(value) for value in raw_vector]
    if len(vector) != EMBEDDING_VECTOR_DIM:
        raise ValueError(
            f"Expected embedding dimension {EMBEDDING_VECTOR_DIM}, got {len(vector)}"
        )
    return vector


def _encode_corpus(texts: list[str]) -> list[list[float]]:
    result = _get_model().encode_corpus(
        texts,
        batch_size=max(len(texts), 1),
        max_length=EMBEDDING_MAX_LENGTH,
        return_dense=True,
        return_sparse=False,
        return_colbert_vecs=False,
    )
    return [
        [float(value) for value in embedding]
        for embedding in result["dense_vecs"]
    ]


class VideoEmbeddingService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.video_repo = VideoRepository(db)
        self.embedding_repo = VideoEmbeddingRepository(db)

    async def encode_query(self, query: str) -> list[float] | None:
        try:
            return await _encode_query(query)
        except Exception:
            logger.warning(
                "Could not create semantic query embedding; "
                "falling back to keyword search",
                exc_info=True,
            )
            return None

    @staticmethod
    def _build_embedding_text(
        caption: str | None,
        description: str | None,
        labels: list[str],
    ) -> str:
        parts = []
        if caption and caption.strip():
            parts.append(f"Caption: {caption.strip()}")
        if description and description.strip():
            parts.append(f"Description: {description.strip()}")
        if labels:
            parts.append(f"Topics: {', '.join(labels)}")
        return "\n".join(parts)

    async def _delete_embedding(self, video_id: UUID) -> None:
        try:
            await self.embedding_repo.delete_by_video_ids([video_id])
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def sync_video(self, video_id: UUID) -> bool:
        source = await self.video_repo.get_embedding_source(video_id)
        if source is None:
            await self._delete_embedding(video_id)
            return True

        video, labels, current_hash, current_model = source
        if video.deleted_at is not None or video.status != VideoStatus.PUBLISHED:
            if current_hash is not None:
                await self._delete_embedding(video_id)
                return True
            return False

        content = self._build_embedding_text(
            video.caption,
            video.description,
            labels,
        )
        if not content:
            if current_hash is not None:
                await self._delete_embedding(video_id)
                return True
            return False

        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if (
            content_hash == current_hash
            and current_model == settings.embedding_model_name
        ):
            return False

        vectors = await asyncio.to_thread(_encode_corpus, [content])
        record = {
            "video_id": video_id,
            "embedding": vectors[0],
            "model_name": settings.embedding_model_name,
            "content_hash": content_hash,
        }
        try:
            await self.embedding_repo.upsert_many([record])
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return True
