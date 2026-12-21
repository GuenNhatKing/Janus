from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.messages import AuthMessage

from app.core.dependencies import (
    get_auth_service,
    get_current_active_user,
    get_current_token,
)
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    EmailVerificationConfirmRequest,
    EmailVerificationRequest,
    MessageResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth_services import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Đăng ký tài khoản mới",
)
async def register(
    payload: RegisterRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    return await auth_service.register(payload=payload)


@router.post(
    "/email-verification/request",
    response_model=MessageResponse,
    summary="Yêu cầu gửi mã OTP xác thực email",
)
async def request_email_verification(
    payload: EmailVerificationRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await auth_service.request_email_verification(payload.email)
    return MessageResponse(message=AuthMessage.EMAIL_VERIFICATION_OTP_SENT.value)


@router.post(
    "/email-verification/confirm",
    response_model=MessageResponse,
    summary="Xác thực email bằng mã OTP",
)
async def confirm_email_verification(
    payload: EmailVerificationConfirmRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await auth_service.confirm_email_verification(payload.email, payload.otp)
    return MessageResponse(message=AuthMessage.EMAIL_VERIFICATION_SUCCEEDED.value)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Đăng nhập và lấy Access/Refresh Token",
)
async def login(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await auth_service.login(
        username=form_data.username,
        password=form_data.password,
    )


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Đăng xuất (Thu hồi token hiện tại)",
)
async def logout(
    current_user: Annotated[User, Depends(get_current_active_user)],
    token: Annotated[str, Depends(get_current_token)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await auth_service.logout(user_id=current_user.id, access_token=token)
    return MessageResponse(message=AuthMessage.LOGOUT_SUCCEEDED.value)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Cấp lại Access Token mới từ Refresh Token",
)
async def refresh_token(
    payload: RefreshTokenRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    return await auth_service.refresh_token(refresh_token=payload.refresh_token)


@router.post(
    "/change-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Đổi mật khẩu cho tài khoản đang đăng nhập",
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> MessageResponse:
    await auth_service.change_password(
        user=current_user,
        old_password=payload.old_password,
        new_password=payload.new_password,
    )
    return MessageResponse(message=AuthMessage.PASSWORD_CHANGED.value)
