# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder-base

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./

FROM builder-base AS builder-web
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync --frozen --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync --frozen --no-dev \
    && rm -rf /app/src/model-weights

FROM builder-base AS builder-worker
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync --frozen --no-dev --extra worker --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync --frozen --no-dev --extra worker

FROM python:3.11-slim AS web

RUN groupadd --system appuser \
    && useradd --system --gid appuser appuser

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY --from=builder-web --chown=appuser:appuser /app/.venv ./.venv
COPY --from=builder-web --chown=appuser:appuser /app/src ./src
COPY --from=builder-web --chown=appuser:appuser /app/alembic ./alembic
COPY --from=builder-web --chown=appuser:appuser /app/alembic.ini ./alembic.ini
COPY --from=builder-web --chown=appuser:appuser /app/scripts ./scripts

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.11-slim AS worker

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system appuser \
    && useradd --system --gid appuser appuser \
    && mkdir -p /app/model-cache \
    && chown appuser:appuser /app/model-cache

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

COPY --from=builder-worker --chown=appuser:appuser /app/.venv ./.venv
COPY --from=builder-worker --chown=appuser:appuser /app/src ./src
COPY --from=builder-worker --chown=appuser:appuser /app/alembic ./alembic
COPY --from=builder-worker --chown=appuser:appuser /app/alembic.ini ./alembic.ini
COPY --from=builder-worker --chown=appuser:appuser /app/scripts ./scripts

USER appuser

CMD ["arq", "worker.WorkerSettings"]
