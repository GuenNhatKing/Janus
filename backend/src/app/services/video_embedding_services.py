import asyncio
import hashlib
import logging
from threading import Lock
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.video import Video
from app.repositories.video import VideoRepository
from app.repositories.video_embedding import VideoEmbeddingRepository

logger = logging.getLogger(__name__)

EMBEDDING_BATCH_SIZE = 8
EMBEDDING_MAX_LENGTH = 512

_model: Any | None = None
_model_lock = Lock()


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


def _encode_query(query: str) -> list[float]:
    result = _get_model().encode_queries(
        [query],
        batch_size=1,
        max_length=EMBEDDING_MAX_LENGTH,
        return_dense=True,
        return_sparse=False,
        return_colbert_vecs=False,
    )
    return [float(value) for value in result["dense_vecs"][0]]


def _encode_corpus(texts: list[str]) -> list[list[float]]:
    result = _get_model().encode_corpus(
        texts,
        batch_size=EMBEDDING_BATCH_SIZE,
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
            return await asyncio.to_thread(_encode_query, query)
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

    async def sync_published_videos(self) -> int:
        rows = await self.video_repo.get_embedding_sources()
        sources: dict[UUID, tuple[Video, list[str], str | None, str | None]] = {}

        for video, label_name, content_hash, model_name in rows:
            if video.id not in sources:
                sources[video.id] = (video, [], content_hash, model_name)
            if label_name is not None:
                sources[video.id][1].append(label_name)

        pending: list[tuple[UUID, str, str]] = []
        stale_video_ids: list[UUID] = []
        for video_id, (video, labels, current_hash, current_model) in sources.items():
            content = self._build_embedding_text(
                video.caption,
                video.description,
                labels,
            )
            if not content:
                if current_hash is not None:
                    stale_video_ids.append(video_id)
                continue
            content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if (
                content_hash != current_hash
                or current_model != settings.embedding_model_name
            ):
                pending.append((video_id, content, content_hash))

        vectors = (
            await asyncio.to_thread(
                _encode_corpus,
                [content for _, content, _ in pending],
            )
            if pending
            else []
        )
        records = [
            {
                "video_id": video_id,
                "embedding": vector,
                "model_name": settings.embedding_model_name,
                "content_hash": content_hash,
            }
            for (video_id, _, content_hash), vector in zip(pending, vectors)
        ]

        if not records and not stale_video_ids:
            return 0

        try:
            await self.embedding_repo.delete_by_video_ids(stale_video_ids)
            await self.embedding_repo.upsert_many(records)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return len(records)
