from app.core.messages import (
    AuthMessage,
    CommentMessage,
    LabelMessage,
    StorageMessage,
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
        super().__init__(
            message=AuthMessage.EMAIL_ALREADY_EXISTS.value,
            status_code=409,
        )


class UsernameAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=AuthMessage.USERNAME_ALREADY_EXISTS.value,
            status_code=409,
        )


class InvalidCredentialsException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=AuthMessage.INVALID_CREDENTIALS.value,
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )


class InvalidTokenException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=AuthMessage.INVALID_TOKEN.value,
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )


class PermissionDeniedException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=AuthMessage.INSUFFICIENT_PERMISSIONS.value,
            status_code=403,
        )


class OldPasswordIncorrectException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=AuthMessage.OLD_PASSWORD_INCORRECT.value,
            status_code=400,
        )


class StorageError(AppException):
    def __init__(self, message: str) -> None:
        super().__init__(message=message, status_code=502)


class StorageFileNotFoundException(AppException):
    def __init__(self, key: str) -> None:
        super().__init__(
            message=f"{StorageMessage.FILE_NOT_FOUND.value}: {key}",
            status_code=404,
        )


class UserNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=UserMessage.NOT_FOUND.value,
            status_code=404,
        )


class UserCannotFollowSelfException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=UserMessage.CANNOT_FOLLOW_SELF.value,
            status_code=400,
        )


class LabelNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.LABEL_NOT_FOUND.value,
            status_code=404,
        )


class LabelAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=LabelMessage.ALREADY_EXISTS.value,
            status_code=409,
        )


class VideoReportAlreadyExistsException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.REPORT_ALREADY_EXISTS.value,
            status_code=409,
        )


class VideoAppealNotAllowedException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.APPEAL_NOT_ALLOWED.value,
            status_code=409,
        )


class VideoAppealAlreadyOpenException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.APPEAL_ALREADY_OPEN.value,
            status_code=409,
        )


class VideoCommentNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(message=CommentMessage.NOT_FOUND.value, status_code=404)


class InvalidCommentParentException(AppException):
    def __init__(self) -> None:
        super().__init__(message=CommentMessage.INVALID_PARENT.value, status_code=400)


class VideoCommentsDisabledException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=CommentMessage.COMMENTS_DISABLED.value,
            status_code=403,
        )


class VideoNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(message=VideoMessage.NOT_FOUND.value, status_code=404)


class VideoForbiddenException(AppException):
    def __init__(self) -> None:
        super().__init__(message=VideoMessage.FORBIDDEN.value, status_code=403)


class VideoUploadNotCompletedException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.UPLOAD_NOT_COMPLETED.value,
            status_code=409,
        )


class UploadingJobNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.UPLOADING_JOB_NOT_FOUND.value,
            status_code=409,
        )


class InvalidThumbnailPathException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.INVALID_THUMBNAIL_PATH.value,
            status_code=400,
        )


class ThumbnailNotFoundException(AppException):
    def __init__(self) -> None:
        super().__init__(
            message=VideoMessage.THUMBNAIL_NOT_FOUND.value,
            status_code=404,
        )


class InvalidVideoUpdateException(AppException):
    def __init__(self) -> None:
        super().__init__(message=VideoMessage.INVALID_UPDATE.value, status_code=422)
