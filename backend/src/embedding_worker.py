import logging
from dataclasses import replace
from typing import Any

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.services.video_embedding_services import VideoEmbeddingService

logger = logging.getLogger(__name__)


async def sync_video_embeddings(ctx: dict[str, Any]) -> None:
    async with AsyncSessionLocal() as db:
        service = VideoEmbeddingService(db)
        try:
            updated_count = await service.sync_published_videos()
        except Exception:
            logger.exception("Video embedding synchronization failed")
            return

    if updated_count:
        logger.info("Synchronized embeddings for %s videos", updated_count)


async def startup(ctx: dict[str, Any]) -> None:
    await sync_video_embeddings(ctx)


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(_redis_settings, conn_timeout=5, conn_retries=5)


class VideoEmbeddingWorkerSettings:
    functions = [sync_video_embeddings]
    cron_jobs = [
        cron(
            sync_video_embeddings,
            minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        ),
    ]
    on_startup = startup
    redis_settings = _redis_settings
    queue_name = "janus:embedding:queue"
    max_jobs = 1
    job_timeout = 3600
    max_tries = 1
    keep_result = 0
    health_check_interval = 15
