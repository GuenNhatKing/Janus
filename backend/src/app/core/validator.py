from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, EmailStr, StringConstraints

from app.core.constants import (
    DISPLAY_NAME_MAX_LENGTH,
    EMAIL_OTP_LENGTH,
    PASSWORD_MIN_LENGTH,
    USERNAME_MAX_LENGTH,
)
from app.core.messages import ValidationMessage
from app.utils.str_normalization import normalize_lowercase, normalize_title_case
from app.utils.str_validation import (
    contains_digit,
    contains_lowercase,
    contains_special_characters,
    contains_tab_or_line_breaks,
    contains_uppercase,
    contains_whitespace,
)


def check_password_whitespace(value: str) -> str:
    if contains_whitespace(value):
        raise ValueError(ValidationMessage.PASSWORD_NO_WHITESPACE.value)

    return value


def check_password_complexity(value: str) -> str:
    if not contains_uppercase(value):
        raise ValueError(ValidationMessage.PASSWORD_NO_UPPERCASE.value)

    if not contains_lowercase(value):
        raise ValueError(ValidationMessage.PASSWORD_NO_LOWERCASE.value)

    if not contains_digit(value):
        raise ValueError(ValidationMessage.PASSWORD_NO_DIGIT.value)

    if not contains_special_characters(value):
        raise ValueError(ValidationMessage.PASSWORD_NO_SPECIAL_CHARACTER.value)

    return value


def check_username(value: str) -> str:
    if contains_whitespace(value):
        raise ValueError(ValidationMessage.USERNAME_NO_WHITESPACE.value)

    if contains_special_characters(value):
        raise ValueError(ValidationMessage.USERNAME_NO_SPECIAL_CHARACTER.value)

    return value


def check_display_name(value: str) -> str:
    if contains_tab_or_line_breaks(value):
        raise ValueError(ValidationMessage.DISPLAY_NAME_NO_LINE_BREAKS.value)

    if contains_digit(value):
        raise ValueError(ValidationMessage.DISPLAY_NAME_NO_DIGIT.value)

    if contains_special_characters(value):
        raise ValueError(ValidationMessage.DISPLAY_NAME_NO_SPECIAL_CHARACTER.value)

    return value


def strip_str(v: Any) -> Any:
    return v.strip() if isinstance(v, str) else v


ValidPassword = Annotated[
    str,
    StringConstraints(min_length=PASSWORD_MIN_LENGTH),
    AfterValidator(check_password_whitespace),
    AfterValidator(check_password_complexity),
]

ValidUsername = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=USERNAME_MAX_LENGTH,
    ),
    AfterValidator(check_username),
    AfterValidator(normalize_lowercase),
]


ValidDisplayName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=DISPLAY_NAME_MAX_LENGTH,
    ),
    AfterValidator(check_display_name),
    AfterValidator(normalize_title_case),
]


ValidEmail = Annotated[
    EmailStr,
    BeforeValidator(strip_str),
    AfterValidator(normalize_lowercase),
]

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

ValidEmailOTP = Annotated[
    str,
    StringConstraints(pattern=rf"^\d{{{EMAIL_OTP_LENGTH}}}$"),
]
