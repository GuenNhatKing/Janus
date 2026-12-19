from enum import Enum


class UserRole(str, Enum):
    USER = "USER"
    MODERATOR = "MODERATOR"
    ADMIN = "ADMIN"


class VideoStatus(str, Enum):
    PROCESSING = "PROCESSING"
    PENDING_REVIEW = "PENDING_REVIEW"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class VideoVisibility(str, Enum):
    PUBLIC = "PUBLIC"
    PRIVATE = "PRIVATE"


class JobName(str, Enum):
    TRANSCODING = "TRANSCODING"  # Xử lí sau khi tải lên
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


class ModerationStatus(str, Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class AppealStatus(str, Enum):
    OPEN = "OPEN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class VideoViolationType(str, Enum):
    # Khiêu dâm, khỏa thân, trang phục phản cảm hoặc nhạy cảm
    SEXUAL_OR_NUDITY = "SEXUAL_OR_NUDITY"

    # Bạo lực, kinh dị, máu me, tai nạn hoặc hành vi nguy hiểm gây sốc
    VIOLENCE_OR_GRAPHIC = "VIOLENCE_OR_GRAPHIC"

    # Tệ nạn xã hội, kích động bạo lực, tội ác, đánh bạc, hủ tục, mê tín dị đoan
    ILLEGAL_ACTS_OR_VICES = "ILLEGAL_ACTS_OR_VICES"

    # Tin giả, thông tin sai sự thật, xuyên tạc, chống phá hoặc gây hoang mang dư luận
    FAKE_NEWS_OR_MISINFORMATION = "FAKE_NEWS_OR_MISINFORMATION"

    # Vu khống, xúc phạm danh dự/nhân phẩm, làm nhục hoặc lộ thông tin riêng tư trái phép
    HARASSMENT_OR_DEFAMATION = "HARASSMENT_OR_DEFAMATION"

    # Vi phạm bản quyền âm thanh, hình ảnh, phim/TV (reup, cắt ghép trái phép)
    COPYRIGHT_INFRINGEMENT = "COPYRIGHT_INFRINGEMENT"

    # Xâm phạm nhãn hiệu, sử dụng trái phép logo, thương hiệu hoặc hình ảnh người nổi tiếng
    TRADEMARK_OR_RIGHTS_VIOLATION = "TRADEMARK_OR_RIGHTS_VIOLATION"

    # Quảng cáo sai sự thật, thổi phồng công dụng, thông tin sản phẩm không khớp thực tế
    MISLEADING_ADVERTISING = "MISLEADING_ADVERTISING"


class RefreshTokenFamilyStatus(str, Enum):
    REVOKED = "REVOKED"
    COMPROMISED = "COMPROMISED"
