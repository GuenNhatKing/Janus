from datetime import datetime, timezone

from app.core.messages import (
    AdminMessage,
    AuthMessage,
    CommentMessage,
    LabelMessage,
    ModerationMessage,
    NotificationMessage,
    StorageMessage,
    UserEnforcementMessage,
    UserMessage,
    VideoMessage,
)


class AppException(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.headers = headers
        super().__init__(message)


class EmailAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.EMAIL_ALREADY_EXISTS.value, 409)


class UsernameAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.USERNAME_ALREADY_EXISTS.value, 409)


class InvalidCredentialsException(AppException):
    def __init__(self) -> None:
        super().__init__(
            AuthMessage.INVALID_CREDENTIALS.value,
            401,
            {"WWW-Authenticate": "Bearer"},
        )


class EmailNotVerifiedException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.EMAIL_NOT_VERIFIED.value, 403)


class InvalidEmailVerificationOTPException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.EMAIL_VERIFICATION_OTP_INVALID.value, 400)


class EmailVerificationOTPAttemptsExceededException(AppException):
    def __init__(self) -> None:
        super().__init__(
            AuthMessage.EMAIL_VERIFICATION_OTP_ATTEMPTS_EXCEEDED.value,
            429,
        )


class EmailVerificationOTPCooldownException(AppException):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            f"{AuthMessage.EMAIL_VERIFICATION_OTP_COOLDOWN.value} "
            f"Thử lại sau {retry_after} giây.",
            429,
            {"Retry-After": str(retry_after)},
        )


class EmailDeliveryFailedException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.EMAIL_DELIVERY_FAILED.value, 502)


class InvalidTokenException(AppException):
    def __init__(self) -> None:
        super().__init__(
            AuthMessage.INVALID_TOKEN.value,
            401,
            {"WWW-Authenticate": "Bearer"},
        )


class PermissionDeniedException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.INSUFFICIENT_PERMISSIONS.value, 403)


class OldPasswordIncorrectException(AppException):
    def __init__(self) -> None:
        super().__init__(AuthMessage.OLD_PASSWORD_INCORRECT.value, 400)


class AdminJobNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(AdminMessage.JOB_NOT_FOUND.value, 404)


class AdminJobRetryNotAllowedException(AppException):
    def __init__(self) -> None:
        super().__init__(AdminMessage.JOB_RETRY_NOT_ALLOWED.value, 409)


class StorageError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, 502)


class StorageFileNotFoundException(AppException):
    def __init__(self, key: str) -> None:
        super().__init__(f"{StorageMessage.FILE_NOT_FOUND.value}: {key}", 404)


class InvalidUserModerationActionException(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, 422)


class UserSuspendedException(AppException):
    def __init__(self, expires_at: datetime) -> None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        expiration = expires_at.astimezone(timezone.utc).strftime(
            "%d/%m/%Y %H:%M UTC"
        )
        super().__init__(
            UserEnforcementMessage.USER_SUSPENDED.value.format(
                expires_at=expiration
            ),
            403,
        )


class UserNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.NOT_FOUND.value, 404)


class UserCannotFollowSelfException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.CANNOT_FOLLOW_SELF.value, 400)


class AvatarUploadNotCompletedException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.AVATAR_UPLOAD_NOT_COMPLETED.value, 409)


class AvatarNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.AVATAR_NOT_FOUND.value, 404)


class AvatarUploadEmptyException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.AVATAR_UPLOAD_EMPTY.value, 422)


class AvatarTooLargeException(AppException):
    def __init__(self) -> None:
        super().__init__(UserMessage.AVATAR_TOO_LARGE.value, 413)


class LabelNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.LABEL_NOT_FOUND.value, 404)


class LabelAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(LabelMessage.ALREADY_EXISTS.value, 409)


class VideoReportAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.REPORT_ALREADY_EXISTS.value, 409)


class VideoAppealNotAllowedException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.APPEAL_NOT_ALLOWED.value, 409)


class VideoAppealAlreadyOpenException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.APPEAL_ALREADY_OPEN.value, 409)


class VideoCommentNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(CommentMessage.NOT_FOUND.value, 404)


class VideoCommentReportAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(CommentMessage.REPORT_ALREADY_EXISTS.value, 409)


class InvalidCommentParentException(AppException):
    def __init__(self) -> None:
        super().__init__(CommentMessage.INVALID_PARENT.value, 400)


class VideoCommentsDisabledException(AppException):
    def __init__(self) -> None:
        super().__init__(CommentMessage.COMMENTS_DISABLED.value, 403)


class VideoNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.NOT_FOUND.value, 404)


class VideoForbiddenException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.FORBIDDEN.value, 403)


class InvalidPlaybackTokenException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.INVALID_PLAYBACK_TOKEN.value, 401)


class VideoPlaybackNotReadyException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.PLAYBACK_NOT_READY.value, 409)


class InvalidVideoPlaylistPathException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.INVALID_PLAYLIST_PATH.value, 400)


class InvalidHLSPlaylistException(AppException):
    def __init__(self, playlist: str) -> None:
        super().__init__(
            VideoMessage.INVALID_HLS_PLAYLIST.value.format(playlist=playlist),
            500,
        )


class VideoUploadNotCompletedException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.UPLOAD_NOT_COMPLETED.value, 409)


class VideoUploadEmptyException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.UPLOAD_EMPTY.value, 409)


class VideoUploadURLNotAllowedException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.UPLOAD_URL_RENEWAL_NOT_ALLOWED.value, 409)


class UploadingJobNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.UPLOADING_JOB_NOT_FOUND.value, 409)


class InvalidThumbnailPathException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.INVALID_THUMBNAIL_PATH.value, 400)


class ThumbnailNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.THUMBNAIL_NOT_FOUND.value, 404)


class ThumbnailUploadEmptyException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.THUMBNAIL_UPLOAD_EMPTY.value, 422)


class ThumbnailTooLargeException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.THUMBNAIL_TOO_LARGE.value, 413)


class NotificationNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(NotificationMessage.NOT_FOUND.value, 404)


class InvalidImageError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, 422)


class VideoThumbnailUpdateNotAllowedException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.THUMBNAIL_UPDATE_NOT_ALLOWED.value, 409)


class VideoProcessingError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, 500)


class VideoDurationExceededError(VideoProcessingError):
    def __init__(self, duration_ms: int) -> None:
        super().__init__(
            VideoMessage.DURATION_EXCEEDED.value.format(duration_ms=duration_ms)
        )


class InvalidVideoUpdateException(AppException):
    def __init__(self) -> None:
        super().__init__(VideoMessage.INVALID_UPDATE.value, 422)


class VideoNotPendingReviewException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.VIDEO_NOT_PENDING_REVIEW.value, 409)


class ModerationClaimConflictException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.VIDEO_ALREADY_CLAIMED.value, 409)


class ModerationClaimNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.VIDEO_NOT_CLAIMED.value, 409)


class ModerationClaimPermissionException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.CLAIM_PERMISSION_DENIED.value, 403)


class ModerationVideoAlreadyReviewedException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.VIDEO_ALREADY_REVIEWED.value, 409)


class VideoReportNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.REPORT_NOT_FOUND.value, 404)


class VideoReportAlreadyProcessedException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.REPORT_ALREADY_PROCESSED.value, 409)


class VideoAppealNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.APPEAL_NOT_FOUND.value, 404)


class VideoAppealAlreadyDecidedException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.APPEAL_ALREADY_DECIDED.value, 409)


class ModeratorCannotReviewOwnRejectionException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.CANNOT_REVIEW_OWN_REJECTION.value, 403)


class ModeratorCannotModerateOwnContentException(AppException):
    def __init__(self) -> None:
        super().__init__(ModerationMessage.CANNOT_MODERATE_OWN_CONTENT.value, 403)


class InvalidModerationReviewException(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message, 422)
