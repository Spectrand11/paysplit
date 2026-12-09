from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.errors import AppError, conflict_error
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.user import User
from app.providers.email import EmailSender, get_email_sender
from app.schemas.auth import (
    AuthMessageResponse,
    AuthTokenRequest,
    EmailRequest,
    LoginRequest,
    PasswordResetRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.schemas.common import ErrorResponse
from app.services.auth import (
    EmailAlreadyRegisteredError,
    InvalidAuthTokenError,
    authenticate_user,
    invalidate_user_tokens,
    request_email_verification,
    request_password_reset,
    register_user,
    reset_password,
    verify_email,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> UserResponse:
    try:
        user = register_user(db, payload)
    except EmailAlreadyRegisteredError as exc:
        raise conflict_error(
            "Email is already registered",
            "email_already_registered",
        ) from exc

    request_email_verification(db, user.email, email_sender)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={401: {"model": ErrorResponse}},
)
def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    user = authenticate_user(db, payload)
    if user is None:
        raise AppError(
            "Invalid email or password",
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="invalid_credentials",
        )

    access_token, expires_in = create_access_token(
        user.id,
        token_version=user.auth_token_version,
    )
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=expires_in,
    )


@router.get(
    "/me",
    response_model=UserResponse,
    responses={401: {"model": ErrorResponse}},
)
def read_current_user(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.post(
    "/verify-email/request",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_verification(
    payload: EmailRequest,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> AuthMessageResponse:
    request_email_verification(db, str(payload.email), email_sender)
    return AuthMessageResponse(
        message="If the account exists, the verification request was accepted"
    )


@router.post(
    "/verify-email",
    response_model=AuthMessageResponse,
    responses={400: {"model": ErrorResponse}},
)
def verify_email_endpoint(
    payload: AuthTokenRequest,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    try:
        verify_email(db, payload.token)
    except InvalidAuthTokenError as exc:
        raise AppError(
            "Invalid or expired verification token",
            status_code=400,
            code="invalid_verification_token",
        ) from exc
    return AuthMessageResponse(message="Email verified successfully")


@router.post(
    "/password-reset/request",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_password_reset_endpoint(
    payload: EmailRequest,
    db: Session = Depends(get_db),
    email_sender: EmailSender = Depends(get_email_sender),
) -> AuthMessageResponse:
    request_password_reset(db, str(payload.email), email_sender)
    return AuthMessageResponse(
        message="If the account exists, the password reset request was accepted"
    )


@router.post(
    "/password-reset",
    response_model=AuthMessageResponse,
    responses={400: {"model": ErrorResponse}},
)
def reset_password_endpoint(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    try:
        reset_password(db, payload.token, payload.new_password)
    except InvalidAuthTokenError as exc:
        raise AppError(
            "Invalid or expired password reset token",
            status_code=400,
            code="invalid_password_reset_token",
        ) from exc
    return AuthMessageResponse(message="Password reset successfully")


@router.post(
    "/logout",
    response_model=AuthMessageResponse,
    responses={401: {"model": ErrorResponse}},
)
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    invalidate_user_tokens(db, current_user)
    return AuthMessageResponse(message="Logged out successfully")
