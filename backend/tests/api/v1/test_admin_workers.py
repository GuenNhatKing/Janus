from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from helpers import (
    ADMIN_PREFIX,
    make_user_data,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole, WorkerStatus, WorkerType
from app.models.worker_node import WorkerNode
from app.services import worker_heartbeat_services
from app.services.worker_heartbeat_services import WorkerHeartbeatTracker

ADMIN_DATA = make_user_data("adminw", "adminw@example.com", "Admin Workers")
MOD_DATA = make_user_data("modw", "modw@example.com", "Mod Workers")
USER_DATA = make_user_data("userw", "userw@example.com", "User Workers")


def _patch_heartbeat_session(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    @asynccontextmanager
    async def _session_cm() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    monkeypatch.setattr(worker_heartbeat_services, "AsyncSessionLocal", _session_cm)


@pytest.mark.asyncio
async def test_admin_workers_auth_and_permissions(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    assert (await client.get(f"{ADMIN_PREFIX}/workers")).status_code == 401
    assert (
        await client.get(f"{ADMIN_PREFIX}/workers", headers=user_headers)
    ).status_code == 403
    assert (
        await client.get(f"{ADMIN_PREFIX}/workers", headers=mod_headers)
    ).status_code == 403

    res = await client.get(f"{ADMIN_PREFIX}/workers", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total_online"] == 0
    assert body["busy_count"] == 0
    assert body["idle_count"] == 0
    assert body["offline_count"] == 0
    assert len(body["by_type"]) == len(WorkerType)
    assert body["items"] == []


@pytest.mark.asyncio
async def test_worker_heartbeat_lifecycle_ignores_cron_and_cleans_stale(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    _patch_heartbeat_session(monkeypatch, db_session)

    now = datetime.now(timezone.utc)
    stale_node = WorkerNode(
        instance_id="DISPATCHER:old-host:999",
        worker_type=WorkerType.DISPATCHER,
        hostname="old-host",
        pid=999,
        queue_name="janus:outbox:queue",
        status=WorkerStatus.OFFLINE,
        active_jobs_count=0,
        max_jobs=1,
        processed_jobs_count=5,
        started_at=now - timedelta(days=2),
        last_heartbeat_at=now - timedelta(hours=25),
    )
    db_session.add(stale_node)
    await db_session.commit()

    tracker = WorkerHeartbeatTracker(
        worker_type=WorkerType.VIDEO_TRANSCODER,
        queue_name="janus:video:queue",
        max_jobs=1,
        interval_seconds=60,
        offline_retention_seconds=86_400,
    )
    await tracker.startup()
    try:
        stale_check = await db_session.get(WorkerNode, stale_node.id)
        assert stale_check is None

        assert tracker.current_status == WorkerStatus.IDLE

        # Cron nội bộ không làm đổi trạng thái BUSY hoặc tăng processed_jobs_count
        await tracker.on_job_start({"job_id": "cron:dispatch_outbox_events:123"})
        await tracker.after_job_end({"job_id": "cron:dispatch_outbox_events:123"})
        assert tracker.current_status == WorkerStatus.IDLE
        assert tracker.active_jobs_count == 0

        await tracker.on_job_start({"job_id": "job-abc-123"})
        assert tracker.current_status == WorkerStatus.BUSY
        assert tracker.active_jobs_count == 1
        assert tracker.current_job_id == "job-abc-123"

        await tracker.after_job_end({"job_id": "job-abc-123"})
        assert tracker.current_status == WorkerStatus.IDLE
        assert tracker.active_jobs_count == 0
        assert tracker.current_job_id is None
    finally:
        await tracker.shutdown()

    assert tracker.current_status == WorkerStatus.IDLE
    res_node = await db_session.get(
        WorkerNode,
        (
            await worker_heartbeat_services.WorkerNodeRepository(
                db_session
            ).get_by_instance_id(tracker.instance_id)
        ).id,
    )
    assert res_node is not None
    assert res_node.status == WorkerStatus.OFFLINE
    assert res_node.processed_jobs_count == 1
    assert res_node.active_jobs_count == 0
    assert res_node.current_job_id is None


@pytest.mark.asyncio
async def test_admin_workers_summary_timeout_and_filters(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    now = datetime.now(timezone.utc)
    db_session.add_all(
        [
            WorkerNode(
                instance_id="VIDEO_TRANSCODER:gpu-1:10",
                worker_type=WorkerType.VIDEO_TRANSCODER,
                hostname="gpu-1",
                pid=10,
                queue_name="janus:video:queue",
                status=WorkerStatus.BUSY,
                active_jobs_count=1,
                max_jobs=1,
                processed_jobs_count=4,
                current_job_id="vid-job-1",
                started_at=now - timedelta(minutes=30),
                last_heartbeat_at=now - timedelta(seconds=20),
            ),
            WorkerNode(
                instance_id="NSFW_MODERATOR:gpu-1:11",
                worker_type=WorkerType.NSFW_MODERATOR,
                hostname="gpu-1",
                pid=11,
                queue_name="janus:nsfw:queue",
                status=WorkerStatus.IDLE,
                active_jobs_count=0,
                max_jobs=1,
                processed_jobs_count=12,
                started_at=now - timedelta(hours=1),
                last_heartbeat_at=now - timedelta(seconds=30),
            ),
            WorkerNode(
                instance_id="VIOLENCE_MODERATOR:gpu-2:12",
                worker_type=WorkerType.VIOLENCE_MODERATOR,
                hostname="gpu-2",
                pid=12,
                queue_name="janus:violence:queue",
                status=WorkerStatus.BUSY,
                active_jobs_count=1,
                max_jobs=1,
                processed_jobs_count=2,
                current_job_id="stuck-job",
                started_at=now - timedelta(hours=2),
                last_heartbeat_at=now - timedelta(seconds=300),
            ),
        ]
    )
    await db_session.commit()

    res_all = await client.get(f"{ADMIN_PREFIX}/workers", headers=admin_headers)
    assert res_all.status_code == 200
    body = res_all.json()
    assert body["total_online"] == 2
    assert body["busy_count"] == 1
    assert body["idle_count"] == 1
    assert body["offline_count"] == 1
    assert len(body["items"]) == 3

    stale_item = next(
        item
        for item in body["items"]
        if item["worker_type"] == WorkerType.VIOLENCE_MODERATOR.value
    )
    assert stale_item["status"] == WorkerStatus.OFFLINE.value
    assert stale_item["is_online"] is False
    assert stale_item["active_jobs_count"] == 0
    assert stale_item["current_job_id"] is None

    res_busy = await client.get(
        f"{ADMIN_PREFIX}/workers",
        params={"status": WorkerStatus.BUSY.value},
        headers=admin_headers,
    )
    assert res_busy.status_code == 200
    assert len(res_busy.json()["items"]) == 1
    assert (
        res_busy.json()["items"][0]["worker_type"]
        == WorkerType.VIDEO_TRANSCODER.value
    )

    res_nsfw = await client.get(
        f"{ADMIN_PREFIX}/workers",
        params={"worker_type": WorkerType.NSFW_MODERATOR.value},
        headers=admin_headers,
    )
    assert res_nsfw.status_code == 200
    assert len(res_nsfw.json()["items"]) == 1
    assert res_nsfw.json()["items"][0]["status"] == WorkerStatus.IDLE.value
