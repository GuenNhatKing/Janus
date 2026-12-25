import json
import math
import random
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import PLAYBACK_TOKEN_EXPIRE_SECONDS
from app.core.security import create_playback_token
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.repositories.video import VideoRepository
from app.schemas.video import LabelResponse, VideoResponse
from app.schemas.video_tracking import (
    VideoFeedItemResponse,
    VideoFeedOwnerResponse,
    VideoFeedResponse,
)
from app.services.avatar_services import get_avatar_download_urls
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.thumbnail_services import get_thumbnail_download_urls

MAX_CANDIDATES_PER_SOURCE = {
    "interest": 50,
    "trending": 30,
    "latest": 20,
}
CANDIDATE_LABEL_LIMIT = 10
CANDIDATE_VIDEOS_PER_LABEL = 10
ENGAGEMENT_WEIGHTS = {
    "view": 1,
    "like": 3,
    "comment": 5,
    "follow": 8,
    "replay": 1,
}


class VideoFeedService:
    @staticmethod
    def _decode(value: str | bytes) -> str:
        return value.decode() if isinstance(value, bytes) else value

    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService,
        redis_service: RedisService,
    ) -> None:
        self.redis = redis_service.client
        self.storage_service = storage_service
        self.video_repo = VideoRepository(db)

    async def get_feed(self, user: User, limit: int) -> VideoFeedResponse:
        metadata_pipeline = self.redis.pipeline(transaction=False)
        metadata_pipeline.zrevrange(
            f"user:labels:{user.id}",
            0,
            -1,
            withscores=True,
        )
        metadata_pipeline.zrevrange(
            "trending:labels",
            0,
            CANDIDATE_LABEL_LIMIT - 1,
        )
        metadata_pipeline.zrevrange(
            "videos:latest",
            0,
            MAX_CANDIDATES_PER_SOURCE["latest"] - 1,
        )
        metadata_pipeline.zrange(f"user:seen:{user.id}", 0, -1)
        (
            user_label_rows,
            trending_label_ids,
            latest_video_ids,
            seen_video_ids,
        ) = await metadata_pipeline.execute()
        user_label_rows = [
            (self._decode(label_id), float(score))
            for label_id, score in user_label_rows
        ]
        trending_label_ids = [
            self._decode(label_id) for label_id in trending_label_ids
        ]
        latest_video_ids = [
            self._decode(video_id) for video_id in latest_video_ids
        ]
        seen_video_ids = {self._decode(video_id) for video_id in seen_video_ids}

        candidate_user_labels = user_label_rows[:CANDIDATE_LABEL_LIMIT]
        label_pipeline = self.redis.pipeline(transaction=False)
        for label_id, _ in candidate_user_labels:
            label_pipeline.zrevrange(
                f"label:videos:{label_id}",
                0,
                CANDIDATE_VIDEOS_PER_LABEL - 1,
            )
        for label_id in trending_label_ids:
            label_pipeline.zrevrange(
                f"label:videos:{label_id}",
                0,
                CANDIDATE_VIDEOS_PER_LABEL - 1,
            )
        label_video_rows = await label_pipeline.execute()

        interest_video_ids: list[str] = []
        for video_ids in label_video_rows[: len(candidate_user_labels)]:
            interest_video_ids.extend(self._decode(video_id) for video_id in video_ids)

        trending_video_ids: list[str] = []
        for video_ids in label_video_rows[len(candidate_user_labels) :]:
            trending_video_ids.extend(self._decode(video_id) for video_id in video_ids)

        source_candidates = {
            "interest": self._unique_candidates(
                interest_video_ids,
                seen_video_ids,
                MAX_CANDIDATES_PER_SOURCE["interest"],
            ),
            "trending": self._unique_candidates(
                trending_video_ids,
                seen_video_ids,
                MAX_CANDIDATES_PER_SOURCE["trending"],
            ),
            "latest": self._unique_candidates(
                latest_video_ids,
                seen_video_ids,
                MAX_CANDIDATES_PER_SOURCE["latest"],
            ),
        }
        candidate_ids = list(
            dict.fromkeys(
                video_id
                for candidates in source_candidates.values()
                for video_id in candidates
            )
        )
        if not candidate_ids:
            return VideoFeedResponse(items=[])

        pipeline = self.redis.pipeline(transaction=False)
        for video_id in candidate_ids:
            pipeline.hgetall(f"video:stats:{video_id}")
        raw_stats = await pipeline.execute()
        stats_by_id = {
            video_id: {
                self._decode(field): self._decode(value)
                for field, value in stats.items()
            }
            for video_id, stats in zip(candidate_ids, raw_stats)
            if stats
        }

        user_label_scores = {
            label_id: float(score)
            for label_id, score in user_label_rows
        }
        max_user_label_score = max(user_label_scores.values(), default=0.0)
        label_denominator = (
            math.log1p(max_user_label_score)
            if max_user_label_score > 0
            else 0.0
        )

        now = datetime.now(timezone.utc)
        engagement_scores: dict[str, float] = {}
        interest_scores: dict[str, float] = {}
        for video_id, stats in stats_by_id.items():
            try:
                label_ids = json.loads(stats.get("labels", "[]"))
                published_at = datetime.fromisoformat(stats["published_at"])
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                continue
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)

            interest_score = 0.0
            if label_ids and label_denominator > 0:
                interest_score = sum(
                    math.log1p(user_label_scores.get(label_id, 0.0))
                    / label_denominator
                    for label_id in label_ids
                ) / len(label_ids)
            interest_scores[video_id] = interest_score

            engagement = sum(
                ENGAGEMENT_WEIGHTS[field] * int(stats.get(field, 0))
                for field in ENGAGEMENT_WEIGHTS
            )
            age_days = max(
                (now - published_at).total_seconds() / 86400,
                0.0,
            )
            engagement_scores[video_id] = engagement * (0.9**age_days)

        max_engagement = max(engagement_scores.values(), default=0.0)
        score_by_id: dict[str, float] = {}
        for video_id, engagement in engagement_scores.items():
            popularity_score = (
                math.log1p(engagement) / math.log1p(max_engagement)
                if max_engagement > 0
                else 0.0
            )
            score_by_id[video_id] = (
                0.6 * interest_scores.get(video_id, 0.0)
                + 0.4 * popularity_score
            )

        ranked_sources = {
            source: sorted(
                (
                    video_id
                    for video_id in candidates
                    if video_id in score_by_id
                ),
                key=lambda video_id: (
                    score_by_id[video_id],
                    random.random(),
                ),
                reverse=True,
            )
            for source, candidates in source_candidates.items()
        }

        selected_by_source = self._select_candidates(ranked_sources, limit)
        ordered_ids = self._interleave(selected_by_source)
        video_ids = [UUID(video_id) for video_id in ordered_ids]
        if not video_ids:
            return VideoFeedResponse(items=[])

        rows = await self.video_repo.get_feed_rows(video_ids)
        rows_by_video: dict[UUID, tuple[Video, User, list[Label]]] = {}
        for video, owner, label in rows:
            item = rows_by_video.get(video.id)
            if item is None:
                rows_by_video[video.id] = (
                    video,
                    owner,
                    [label] if label is not None else [],
                )
            elif label is not None:
                item[2].append(label)

        avatar_urls = [
            owner.avatar_url for _, owner, _ in rows_by_video.values()
        ]
        signed_avatar_urls = dict(
            zip(
                avatar_urls,
                await get_avatar_download_urls(
                    storage_service=self.storage_service,
                    avatar_urls=avatar_urls,
                ),
                strict=True,
            )
        )
        thumbnail_paths = [
            video.thumbnail_path for video, _, _ in rows_by_video.values()
        ]
        signed_thumbnail_urls = dict(
            zip(
                thumbnail_paths,
                await get_thumbnail_download_urls(
                    storage_service=self.storage_service,
                    thumbnail_paths=thumbnail_paths,
                ),
                strict=True,
            )
        )

        items: list[VideoFeedItemResponse] = []
        for video_id in video_ids:
            item = rows_by_video.get(video_id)
            if item is None:
                continue
            video, owner, labels = item
            token, _ = create_playback_token(
                video_id=video.id,
                user_id=user.id,
                expires_delta=timedelta(seconds=PLAYBACK_TOKEN_EXPIRE_SECONDS),
            )
            playback_url = (
                f"/api/v1/videos/{video.id}/hls/master.m3u8?"
                f"{urlencode({'token': token})}"
            )
            video_response = VideoResponse.model_validate(video).model_copy(
                update={
                    "thumbnail_url": signed_thumbnail_urls.get(video.thumbnail_path)
                }
            )
            items.append(
                VideoFeedItemResponse(
                    **video_response.model_dump(),
                    owner=VideoFeedOwnerResponse(
                        id=owner.id,
                        username=owner.username,
                        display_name=owner.display_name,
                        avatar_url=signed_avatar_urls.get(
                            owner.avatar_url,
                            owner.avatar_url,
                        ),
                    ),
                    labels=[
                        LabelResponse.model_validate(label)
                        for label in labels
                    ],
                    playback_url=playback_url,
                    playback_expires_in=PLAYBACK_TOKEN_EXPIRE_SECONDS,
                )
            )
        return VideoFeedResponse(items=items)

    @staticmethod
    def _unique_candidates(
        candidates: list[str],
        seen_video_ids: set[str],
        limit: int,
    ) -> list[str]:
        return list(
            dict.fromkeys(
                video_id
                for video_id in candidates
                if video_id not in seen_video_ids
            )
        )[:limit]

    @staticmethod
    def _select_candidates(
        ranked_sources: dict[str, list[str]],
        limit: int,
    ) -> dict[str, list[str]]:
        shares = {
            "interest": round(limit * 0.5),
            "trending": round(limit * 0.3),
            "latest": limit - round(limit * 0.5) - round(limit * 0.3),
        }
        selected = {source: [] for source in ranked_sources}
        selected_ids: set[str] = set()

        for source in ("interest", "trending", "latest"):
            for video_id in ranked_sources[source]:
                if len(selected[source]) >= shares[source]:
                    break
                if video_id in selected_ids:
                    continue
                selected[source].append(video_id)
                selected_ids.add(video_id)

        while len(selected_ids) < limit:
            added = False
            for source in ("interest", "trending", "latest"):
                for video_id in ranked_sources[source]:
                    if video_id in selected_ids:
                        continue
                    selected[source].append(video_id)
                    selected_ids.add(video_id)
                    added = True
                    break
                if len(selected_ids) >= limit:
                    break
            if not added:
                break
        return selected

    @staticmethod
    def _interleave(selected: dict[str, list[str]]) -> list[str]:
        ordered: list[str] = []
        max_items = max((len(items) for items in selected.values()), default=0)
        for index in range(max_items):
            for source in ("interest", "trending", "latest"):
                if index < len(selected[source]):
                    ordered.append(selected[source][index])
        return ordered
