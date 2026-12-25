import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from redis.exceptions import RedisError
from sqlalchemy import case, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoTrackingActionType
from app.models.label import Label
from app.models.video import Video
from app.repositories.video_tracking_log import VideoTrackingLogRepository
from app.services.redis_services import RedisService

logger = logging.getLogger(__name__)

TRACKING_DEDUP_TTL_SECONDS = 3600
USER_LABELS_TTL_SECONDS = 30 * 24 * 60 * 60
USER_SEEN_TTL_SECONDS = 3 * 24 * 60 * 60
USER_SEEN_MAX_ITEMS = 200
VIDEO_LABEL_INDEX_MAX_ITEMS = 50
LATEST_VIDEO_INDEX_MAX_ITEMS = 100

ZADD_TRIM_SORTED_SET_SCRIPT = """
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[2])
local max_items = tonumber(ARGV[3])
if redis.call('ZCARD', KEYS[1]) > max_items then
    redis.call('ZREMRANGEBYRANK', KEYS[1], 0, -(max_items + 1))
end
return 1
"""

TRACKING_EVENT_SCRIPT = """
if redis.call('SET', KEYS[1], '1', 'NX', 'EX', ARGV[1]) == false then
    return 0
end

redis.call('LPUSH', KEYS[2], ARGV[2])

if ARGV[3] ~= '' and ARGV[4] ~= '' and ARGV[9] == 'VIEW' then
    redis.call('ZADD', KEYS[3], ARGV[5], ARGV[4])
    if redis.call('ZCARD', KEYS[3]) > 200 then
        redis.call('ZREMRANGEBYRANK', KEYS[3], 0, -201)
    end
    redis.call('EXPIRE', KEYS[3], ARGV[6])
end

if ARGV[7] == '1' and ARGV[8] ~= '' then
    local action = ARGV[9]
    if action == 'VIEW' then
        redis.call('HINCRBY', KEYS[4], 'view', 1)
        if tonumber(ARGV[10]) > 0 then
            redis.call('HINCRBY', KEYS[4], 'replay', tonumber(ARGV[10]))
        end
    elseif action == 'LIKE' then
        redis.call('HINCRBY', KEYS[4], 'like', 1)
    elseif action == 'COMMENT' then
        redis.call('HINCRBY', KEYS[4], 'comment', 1)
    elseif action == 'FOLLOW' then
        redis.call('HINCRBY', KEYS[4], 'follow', 1)
    end

    local labels_raw = redis.call('HGET', KEYS[4], 'labels') or '[]'
    local labels = cjson.decode(labels_raw)
    local points = tonumber(ARGV[11])
    for _, label_id in ipairs(labels) do
        redis.call('ZINCRBY', KEYS[5], points, label_id)
        redis.call('ZINCRBY', KEYS[6], points, label_id)
    end
end

if redis.call('EXISTS', KEYS[6]) == 1 then
    redis.call('EXPIRE', KEYS[6], ARGV[12])
end

return 1
"""


class VideoFeedIndexService:
    def __init__(self, redis_service: RedisService) -> None:
        self.redis = redis_service.client

    async def sync_video(
        self,
        video: Video,
        labels: list[Label],
        *,
        raise_on_error: bool = False,
    ) -> None:
        try:
            await self._sync_video(video, labels)
        except (RedisError, OSError, TimeoutError):
            if raise_on_error:
                raise
            logger.exception("Could not synchronize feed index for video %s", video.id)

    async def _sync_video(self, video: Video, labels: list[Label]) -> None:
        stats_key = f"video:stats:{video.id}"
        current_labels = await self.redis.hget(stats_key, "labels")
        previous_label_ids = (
            set(json.loads(current_labels)) if current_labels else set()
        )
        label_ids = [str(label.id) for label in labels]
        is_feed_visible = (
            video.deleted_at is None
            and video.status.value == "PUBLISHED"
            and video.visibility.value == "PUBLIC"
            and video.hls_master_path is not None
        )
        published_at = video.published_at or video.created_at
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        timestamp = published_at.timestamp()

        pipeline = self.redis.pipeline(transaction=True)
        if not is_feed_visible:
            pipeline.hset(stats_key, "labels", json.dumps(label_ids))
            pipeline.zrem("videos:latest", str(video.id))
            for label_id in previous_label_ids:
                pipeline.zrem(f"label:videos:{label_id}", str(video.id))
            await pipeline.execute()
            return

        pipeline.hsetnx(stats_key, "view", video.view_count)
        pipeline.hsetnx(stats_key, "like", video.like_count)
        pipeline.hsetnx(stats_key, "comment", video.comment_count)
        pipeline.hsetnx(stats_key, "follow", 0)
        pipeline.hsetnx(stats_key, "replay", 0)
        pipeline.hset(
            stats_key,
            mapping={
                "owner_id": str(video.owner_id),
                "published_at": published_at.isoformat(),
                "created_at": video.created_at.isoformat(),
                "duration": video.video_duration_ms or 0,
                "labels": json.dumps(label_ids),
            },
        )
        pipeline.eval(
            ZADD_TRIM_SORTED_SET_SCRIPT,
            1,
            "videos:latest",
            timestamp,
            str(video.id),
            LATEST_VIDEO_INDEX_MAX_ITEMS,
        )
        for label_id in previous_label_ids - set(label_ids):
            pipeline.zrem(f"label:videos:{label_id}", str(video.id))
        for label_id in label_ids:
            label_key = f"label:videos:{label_id}"
            pipeline.eval(
                ZADD_TRIM_SORTED_SET_SCRIPT,
                1,
                label_key,
                timestamp,
                str(video.id),
                VIDEO_LABEL_INDEX_MAX_ITEMS,
            )
        await pipeline.execute()

    async def remove_video(
        self,
        video_id: UUID,
        *,
        raise_on_error: bool = False,
    ) -> None:
        try:
            await self._remove_video(video_id)
        except (RedisError, OSError, TimeoutError):
            if raise_on_error:
                raise
            logger.exception("Could not remove video %s from feed index", video_id)

    async def _remove_video(self, video_id: UUID) -> None:
        stats_key = f"video:stats:{video_id}"
        current_labels = await self.redis.hget(stats_key, "labels")
        label_ids = json.loads(current_labels) if current_labels else []
        pipeline = self.redis.pipeline(transaction=True)
        pipeline.zrem("videos:latest", str(video_id))
        for label_id in label_ids:
            pipeline.zrem(f"label:videos:{label_id}", str(video_id))
        pipeline.delete(stats_key)
        await pipeline.execute()

    async def remove_label(self, label_id: UUID) -> None:
        try:
            await self._remove_label(label_id)
        except (RedisError, OSError, TimeoutError):
            logger.exception("Could not remove label %s from feed index", label_id)

    async def _remove_label(self, label_id: UUID) -> None:
        label_id_value = str(label_id)
        stats_keys = [
            key async for key in self.redis.scan_iter(match="video:stats:*")
        ]
        stats_pipeline = self.redis.pipeline(transaction=False)
        for stats_key in stats_keys:
            stats_pipeline.hget(stats_key, "labels")
        label_values = await stats_pipeline.execute()

        pipeline = self.redis.pipeline(transaction=False)
        for stats_key, raw_labels in zip(stats_keys, label_values):
            if not raw_labels:
                continue
            labels = json.loads(raw_labels)
            if label_id_value in labels:
                pipeline.hset(
                    stats_key,
                    "labels",
                    json.dumps(
                        [item for item in labels if item != label_id_value]
                    ),
                )

        user_label_keys = [
            key async for key in self.redis.scan_iter(match="user:labels:*")
        ]
        for user_label_key in user_label_keys:
            pipeline.zrem(user_label_key, label_id_value)
        pipeline.zrem("trending:labels", label_id_value)
        pipeline.delete(f"label:videos:{label_id_value}")
        await pipeline.execute()


class VideoTrackingService:
    def __init__(self, redis_service: RedisService) -> None:
        self.redis = redis_service.client

    async def record_event(
        self,
        user_id: UUID,
        video_id: UUID | None,
        action_type: VideoTrackingActionType,
        watch_time: int = 0,
        replay_count: int = 0,
        qualified_view: bool = True,
        event_id: UUID | None = None,
    ) -> bool:
        event_uuid = event_id or uuid4()
        created_at = datetime.now(timezone.utc)
        video_id_value = str(video_id) if video_id is not None else ""
        stats_key = f"video:stats:{video_id_value}" if video_id_value else ""
        action_points = {
            VideoTrackingActionType.VIEW: 1,
            VideoTrackingActionType.LIKE: 3,
            VideoTrackingActionType.COMMENT: 5,
            VideoTrackingActionType.FOLLOW: 8,
        }
        points = action_points[action_type]
        if action_type == VideoTrackingActionType.VIEW and qualified_view:
            points += replay_count

        try:
            event = {
                "event_id": str(event_uuid),
                "user_id": str(user_id),
                "video_id": video_id_value or None,
                "action_type": action_type.value,
                "watch_time": watch_time,
                "replay_count": replay_count,
                "created_at": created_at.isoformat(),
                "qualified_view": qualified_view,
            }
            result = await self.redis.eval(
                TRACKING_EVENT_SCRIPT,
                6,
                f"tracking:dedup:{event_uuid}",
                "tracking:events",
                f"user:seen:{user_id}",
                stats_key or "video:stats:__none__",
                "trending:labels",
                f"user:labels:{user_id}",
                TRACKING_DEDUP_TTL_SECONDS,
                json.dumps(event, separators=(",", ":")),
                str(user_id),
                video_id_value,
                str(int(created_at.timestamp() * 1000)),
                USER_SEEN_TTL_SECONDS,
                int(qualified_view),
                video_id_value,
                action_type.value,
                replay_count,
                points,
                USER_LABELS_TTL_SECONDS,
            )
            return bool(result)
        except (RedisError, OSError, TimeoutError):
            if action_type == VideoTrackingActionType.VIEW:
                raise
            logger.exception(
                "Could not record %s tracking event for user %s and video %s",
                action_type.value,
                user_id,
                video_id,
            )
            return False

    async def find_recent_video_by_owner(
        self,
        user_id: UUID,
        owner_id: UUID,
    ) -> UUID | None:
        try:
            video_ids = await self.redis.zrevrange(
                f"user:seen:{user_id}",
                0,
                USER_SEEN_MAX_ITEMS - 1,
            )
            video_ids = [
                video_id.decode() if isinstance(video_id, bytes) else video_id
                for video_id in video_ids
            ]
            if not video_ids:
                return None

            pipeline = self.redis.pipeline(transaction=False)
            for video_id in video_ids:
                pipeline.hget(f"video:stats:{video_id}", "owner_id")
            owners = await pipeline.execute()
            for video_id, video_owner_id in zip(video_ids, owners):
                if isinstance(video_owner_id, bytes):
                    video_owner_id = video_owner_id.decode()
                if video_owner_id == str(owner_id):
                    return UUID(video_id)
        except (RedisError, OSError, TimeoutError):
            logger.exception(
                "Could not resolve the recent source video for user %s and author %s",
                user_id,
                owner_id,
            )
        return None


class VideoTrackingFlushService:
    def __init__(self, db: AsyncSession, redis_service: RedisService) -> None:
        self.db = db
        self.redis = redis_service.client
        self.tracking_repo = VideoTrackingLogRepository(db)

    async def flush(self, batch_size: int = 500) -> int:
        raw_events = await self.redis.lrange("tracking:processing", 0, batch_size - 1)
        if len(raw_events) < batch_size:
            pipeline = self.redis.pipeline(transaction=False)
            for _ in range(batch_size - len(raw_events)):
                pipeline.rpoplpush(
                    "tracking:events",
                    "tracking:processing",
                )
            moved_events = await pipeline.execute()
            raw_events.extend(event for event in moved_events if event is not None)

        if not raw_events:
            return 0

        events: list[dict[str, Any]] = []
        parsed_events: list[dict[str, Any]] = []
        for raw_event in raw_events:
            try:
                event = json.loads(raw_event)
                if not isinstance(event, dict):
                    raise ValueError("Tracking event must be a JSON object")
                events.append(
                    {
                        "event_id": UUID(event["event_id"]),
                        "user_id": UUID(event["user_id"]),
                        "video_id": UUID(event["video_id"])
                        if event.get("video_id")
                        else None,
                        "action_type": VideoTrackingActionType(event["action_type"]),
                        "watch_time": int(event.get("watch_time", 0)),
                        "replay_count": int(event.get("replay_count", 0)),
                        "created_at": datetime.fromisoformat(event["created_at"]),
                    }
                )
                parsed_events.append(event)
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                logger.exception("Discarding invalid video tracking event")
                await self.redis.lrem("tracking:processing", 1, raw_event)

        if not events:
            return len(raw_events)

        try:
            inserted = await self.tracking_repo.insert_many_ignore_duplicates(events)
            inserted_ids = {str(event_id) for event_id in inserted}
            qualified_views: dict[UUID, int] = {}
            for event in parsed_events:
                video_id = event.get("video_id")
                if (
                    event["event_id"] in inserted_ids
                    and event["action_type"] == VideoTrackingActionType.VIEW.value
                    and event.get("qualified_view")
                    and video_id
                ):
                    inserted_ids.remove(event["event_id"])
                    video_uuid = UUID(video_id)
                    qualified_views[video_uuid] = qualified_views.get(video_uuid, 0) + 1

            if qualified_views:
                await self.db.execute(
                    update(Video)
                    .where(Video.id.in_(qualified_views))
                    .values(
                        view_count=Video.view_count
                        + case(
                            qualified_views,
                            value=Video.id,
                            else_=0,
                        )
                    )
                )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        pipeline = self.redis.pipeline(transaction=False)
        for raw_event in raw_events:
            pipeline.lrem("tracking:processing", 1, raw_event)
        await pipeline.execute()
        return len(raw_events)


async def decay_trending_labels(redis_service: RedisService) -> int:
    redis = redis_service.client
    entries = [
        (label_id, float(score) * 0.9)
        for label_id, score in await redis.zrange(
            "trending:labels",
            0,
            -1,
            withscores=True,
        )
    ]
    updated = 0

    for start in range(0, len(entries), 500):
        pipeline = redis.pipeline(transaction=False)
        for label_id, score in entries[start : start + 500]:
            if score < 0.1:
                pipeline.zrem("trending:labels", label_id)
            else:
                pipeline.zadd("trending:labels", {label_id: score})
        await pipeline.execute()
        updated += len(entries[start : start + 500])

    return updated
