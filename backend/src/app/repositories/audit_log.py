from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import AuditAction, AuditTargetType, UserRole
from app.models.audit_log import AuditLog
from app.models.user import User
from app.repositories.base import BaseRepository, Page


@dataclass
class ModeratorAuditStats:
    moderator_id: UUID
    moderator_username: str
    total_actions: int
    claimed_videos: int
    released_videos: int
    approved_videos: int
    rejected_videos: int
    removed_comments: int
    resolved_reports: int
    dismissed_reports: int
    approved_appeals: int
    rejected_appeals: int
    warnings_sent: int
    suspensions_issued: int


class AuditLogRepository(BaseRepository[AuditLog]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AuditLog)

    async def create_many(
        self,
        items: Sequence[dict[str, Any]],
    ) -> list[AuditLog]:
        logs = [AuditLog(**item) for item in items]
        if logs:
            self.db.add_all(logs)
            await self.db.flush()
        return logs

    async def get_with_filters(
        self,
        page: int,
        page_size: int,
        actor_id: UUID | None,
        actor_role: UserRole | None,
        action: AuditAction | None,
        target_type: AuditTargetType | None,
        target_id: UUID | None,
        from_date: datetime | None,
        to_date: datetime | None,
    ) -> Page[AuditLog]:
        conditions = []

        if actor_id is not None:
            conditions.append(AuditLog.actor_id == actor_id)
        if actor_role is not None:
            conditions.append(AuditLog.actor_role == actor_role)
        if action is not None:
            conditions.append(AuditLog.action == action)
        if target_type is not None:
            conditions.append(AuditLog.target_type == target_type)
        if target_id is not None:
            conditions.append(AuditLog.target_id == target_id)
        if from_date is not None:
            normalized_from = (
                from_date.replace(tzinfo=timezone.utc)
                if from_date.tzinfo is None
                else from_date.astimezone(timezone.utc)
            )
            conditions.append(AuditLog.created_at >= normalized_from)
        if to_date is not None:
            normalized_to = (
                to_date.replace(tzinfo=timezone.utc)
                if to_date.tzinfo is None
                else to_date.astimezone(timezone.utc)
            )
            conditions.append(AuditLog.created_at <= normalized_to)

        total = await self.count(conditions)
        total_pages = (total + page_size - 1) // page_size
        items_stmt = (
            select(AuditLog)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def get_moderator_stats(self) -> list[ModeratorAuditStats]:
        stmt = (
            select(
                User.id.label("moderator_id"),
                User.username.label("moderator_username"),
                func.count(AuditLog.id).label("total_actions"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.VIDEO_CLAIMED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("claimed_videos"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.VIDEO_RELEASED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("released_videos"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.VIDEO_APPROVED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("approved_videos"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.VIDEO_REJECTED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("rejected_videos"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.COMMENT_REMOVED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("removed_comments"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                AuditLog.action == AuditAction.VIDEO_REPORT_RESOLVED,
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("resolved_reports"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                AuditLog.action == AuditAction.VIDEO_REPORT_DISMISSED,
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("dismissed_reports"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.APPEAL_APPROVED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("approved_appeals"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.APPEAL_REJECTED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("rejected_appeals"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.USER_WARNED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("warnings_sent"),
                func.coalesce(
                    func.sum(
                        case(
                            (AuditLog.action == AuditAction.USER_SUSPENDED, 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label("suspensions_issued"),
            )
            .select_from(User)
            .outerjoin(
                AuditLog,
                (AuditLog.actor_id == User.id)
                & (AuditLog.actor_role == UserRole.MODERATOR),
            )
            .where(
                User.role == UserRole.MODERATOR,
                User.deleted_at.is_(None),
            )
            .group_by(User.id, User.username)
            .order_by(
                func.count(AuditLog.id).desc(),
                User.username.asc(),
            )
        )
        result = await self.db.execute(stmt)
        return [
            ModeratorAuditStats(
                moderator_id=row.moderator_id,
                moderator_username=row.moderator_username,
                total_actions=row.total_actions,
                claimed_videos=row.claimed_videos,
                released_videos=row.released_videos,
                approved_videos=row.approved_videos,
                rejected_videos=row.rejected_videos,
                removed_comments=row.removed_comments,
                resolved_reports=row.resolved_reports,
                dismissed_reports=row.dismissed_reports,
                approved_appeals=row.approved_appeals,
                rejected_appeals=row.rejected_appeals,
                warnings_sent=row.warnings_sent,
                suspensions_issued=row.suspensions_issued,
            )
            for row in result
        ]
