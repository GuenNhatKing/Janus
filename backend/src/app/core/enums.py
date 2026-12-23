from enum import Enum, IntEnum


class UserRole(str, Enum):
    USER = "USER"
    MODERATOR = "MODERATOR"
    ADMIN = "ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class AdminAssignableRole(str, Enum):
    USER = "USER"
    MODERATOR = "MODERATOR"
    ADMIN = "ADMIN"


class VideoStatus(str, Enum):
    UPLOADING = "UPLOADING"
    TRANSCODING = "TRANSCODING"
    AI_MODERATING = "AI_MODERATING"
    PROCESSING = "PROCESSING"
    PENDING_REVIEW = "PENDING_REVIEW"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class AIModerationCategory(str, Enum):
    NSFW = "NSFW"
    VIOLENCE = "VIOLENCE"


class AIModerationStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    ALLOW = "ALLOW"
    REVIEW = "REVIEW"
    BLOCK = "BLOCK"
    FAILED = "FAILED"


class VideoVisibility(str, Enum):
    PUBLIC = "PUBLIC"
    PRIVATE = "PRIVATE"


class VideoMimeType(str, Enum):
    MP4 = "video/mp4"


class JobName(str, Enum):
    UPLOADING = "UPLOADING"
    TRANSCODING = "TRANSCODING"
    NSFW_MODERATING = "NSFW_MODERATING"
    VIOLENCE_MODERATING = "VIOLENCE_MODERATING"


class JobStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ReportStatus(str, Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class ReportResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class ModerationStatus(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class UserModerationActionType(str, Enum):
    VIDEO_REJECTED = "VIDEO_REJECTED"
    COMMENT_REMOVED = "COMMENT_REMOVED"
    WARNING = "WARNING"
    SUSPENSION = "SUSPENSION"


class UserSuspensionDuration(IntEnum):
    THREE_DAYS = 3
    SEVEN_DAYS = 7
    FOURTEEN_DAYS = 14
    THIRTY_DAYS = 30


class AppealStatus(str, Enum):
    OPEN = "OPEN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AppealDecisionStatus(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class OutboxEventStatus(str, Enum):
    PENDING = "PENDING"
    ENQUEUED = "ENQUEUED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


class VideoViolationType(str, Enum):
    SEXUAL_OR_NUDITY = "SEXUAL_OR_NUDITY"
    VIOLENCE_OR_GRAPHIC = "VIOLENCE_OR_GRAPHIC"
    ILLEGAL_ACTS_OR_VICES = "ILLEGAL_ACTS_OR_VICES"
    FAKE_NEWS_OR_MISINFORMATION = "FAKE_NEWS_OR_MISINFORMATION"
    HARASSMENT_OR_DEFAMATION = "HARASSMENT_OR_DEFAMATION"
    COPYRIGHT_INFRINGEMENT = "COPYRIGHT_INFRINGEMENT"
    TRADEMARK_OR_RIGHTS_VIOLATION = "TRADEMARK_OR_RIGHTS_VIOLATION"
    MISLEADING_ADVERTISING = "MISLEADING_ADVERTISING"


class RefreshTokenFamilyStatus(str, Enum):
    REVOKED = "REVOKED"
    COMPROMISED = "COMPROMISED"
