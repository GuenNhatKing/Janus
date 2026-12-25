import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exception_handlers import register_exception_handlers
from app.services.video_embedding_services import preload_embedding_model

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    redis_pool = redis.ConnectionPool.from_url(
        settings.redis_url,
        max_connections=settings.redis_pool_max_connections,
        decode_responses=True,
    )
    app.state.redis_client = redis.Redis(connection_pool=redis_pool)

    try:
        try:
            await asyncio.to_thread(preload_embedding_model)
        except Exception:
            logger.warning(
                "Could not preload semantic embedding model on startup; "
                "first semantic search will retry or fall back to keyword search",
                exc_info=True,
            )
        yield
    finally:
        await redis_pool.disconnect()


app = FastAPI(title="Janus Backend API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[str(origin) for origin in settings.backend_cors_origins],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)

app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
