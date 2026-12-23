import secrets

from app.core.constants import EMAIL_OTP_LENGTH


def generate_otp() -> str:
    return f"{secrets.randbelow(10 ** EMAIL_OTP_LENGTH):0{EMAIL_OTP_LENGTH}d}"
