import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.core.enums import WorkerStatus, WorkerType
from app.models.base import Base, TimestampMixin


class WorkerNode(Base, TimestampMixin):
    __tablename__ = "worker_nodes"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    instance_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
    )
    worker_type: Mapped[WorkerType] = mapped_column(
        SAEnum(WorkerType, name="worker_type", native_enum=False),
        nullable=False,
        index=True,
    )
    hostname: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    pid: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    queue_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )
    status: Mapped[WorkerStatus] = mapped_column(
        SAEnum(WorkerStatus, name="worker_status", native_enum=False),
        nullable=False,
        default=WorkerStatus.IDLE,
        index=True,
    )
    active_jobs_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    max_jobs: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    processed_jobs_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    current_job_id: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        default=None,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
