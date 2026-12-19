from app.core.messages import AuthMessage


class AppException(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        headers: dict[str, str] | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.headers = headers
        super().__init__(message)


# --- Auth Exceptions ---


class EmailAlreadyExistsException(AppException):
    def __init__(self):
        super().__init__(
            message=AuthMessage.EMAIL_ALREADY_EXISTS.value,
            status_code=409,
        )


class UsernameAlreadyExistsException(AppException):
    def __init__(self):
        super().__init__(
            message=AuthMessage.USERNAME_ALREADY_EXISTS.value,
            status_code=409,
        )


class InvalidCredentialsException(AppException):
    def __init__(self):
        super().__init__(
            message=AuthMessage.INVALID_CREDENTIALS.value,
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )


class InvalidTokenException(AppException):
    def __init__(self):
        super().__init__(
            message=AuthMessage.INVALID_TOKEN.value,
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )


class OldPasswordIncorrectException(AppException):
    def __init__(self):
        super().__init__(
            message=AuthMessage.OLD_PASSWORD_INCORRECT.value,
            status_code=400,
        )
