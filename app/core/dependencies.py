import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise _authentication_error()

    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _authentication_error() from None

    subject = payload.get("sub")
    if not isinstance(subject, str):
        raise _authentication_error()

    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        raise _authentication_error() from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _authentication_error()

    token_version = payload.get("ver")
    if token_version != user.auth_token_version:
        raise _authentication_error()

    return user


def get_verified_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_verified:
        raise AppError(
            "Email verification is required",
            status_code=403,
            code="email_verification_required",
        )
    return current_user


def _authentication_error() -> AppError:
    return AppError(
        "Invalid or expired authentication credentials",
        status_code=401,
        code="invalid_authentication",
    )
