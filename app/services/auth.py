import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.domain.emails import normalize_email
from app.models.auth_tokens import EmailVerificationToken, PasswordResetToken
from app.models.user import User
from app.providers.email import EmailMessage, EmailSender
from app.schemas.auth import LoginRequest, RegisterRequest

_DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-timing")
logger = logging.getLogger(__name__)


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidAuthTokenError(Exception):
    pass


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, _token_hash(token)


def _send_email_safely(sender: EmailSender, message: EmailMessage) -> bool:
    try:
        sender.send(message)
    except Exception:
        logger.exception("Authentication email delivery failed")
        return False
    return True


def _deliver_auth_email(
    db: Session,
    token: EmailVerificationToken | PasswordResetToken,
    sender: EmailSender,
    message: EmailMessage,
) -> None:
    if _send_email_safely(sender, message):
        return

    # Do not leave a token usable when delivery did not succeed.
    db.delete(token)
    db.commit()


def register_user(db: Session, data: RegisterRequest) -> User:
    email = normalize_email(str(data.email))

    if _find_user_id_by_email(db, email) is not None:
        raise EmailAlreadyRegisteredError

    user = User(
        email=email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
    )
    db.add(user)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_email_unique_violation(exc):
            raise EmailAlreadyRegisteredError from exc
        raise

    db.refresh(user)
    return user


def authenticate_user(db: Session, data: LoginRequest) -> User | None:
    email = normalize_email(str(data.email))
    user = db.scalar(select(User).where(User.email == email))

    if user is None:
        verify_password(data.password, _DUMMY_PASSWORD_HASH)
        return None

    if not verify_password(data.password, user.password_hash):
        return None

    if not user.is_active:
        return None

    return user


def request_email_verification(
    db: Session,
    email: str,
    sender: EmailSender,
) -> None:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or user.is_verified or not user.is_active:
        return

    now = datetime.now(UTC)
    for existing in db.scalars(
        select(EmailVerificationToken).where(
            EmailVerificationToken.user_id == user.id,
            EmailVerificationToken.used_at.is_(None),
        )
    ).all():
        existing.used_at = now

    raw_token, token_hash = _new_token()
    token = EmailVerificationToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=now
        + timedelta(minutes=get_settings().email_verification_expire_minutes),
    )
    db.add(token)
    db.commit()
    _deliver_auth_email(
        db,
        token,
        sender,
        EmailMessage(
            recipient=user.email,
            subject="Verify your PaySplit email",
            body=(
                "Use this verification token to verify your PaySplit account: "
                f"{raw_token}"
            ),
        ),
    )


def verify_email(db: Session, raw_token: str) -> None:
    now = datetime.now(UTC)
    token = db.scalar(
        select(EmailVerificationToken)
        .where(
            EmailVerificationToken.token_hash == _token_hash(raw_token),
            EmailVerificationToken.used_at.is_(None),
            EmailVerificationToken.expires_at > now,
        )
        .with_for_update()
    )
    if token is None:
        raise InvalidAuthTokenError

    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise InvalidAuthTokenError

    token.used_at = now
    user.is_verified = True
    db.commit()


def request_password_reset(
    db: Session,
    email: str,
    sender: EmailSender,
) -> None:
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or not user.is_active:
        return

    now = datetime.now(UTC)
    for existing in db.scalars(
        select(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
    ).all():
        existing.used_at = now

    raw_token, token_hash = _new_token()
    token = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=now
        + timedelta(minutes=get_settings().password_reset_expire_minutes),
    )
    db.add(token)
    db.commit()
    _deliver_auth_email(
        db,
        token,
        sender,
        EmailMessage(
            recipient=user.email,
            subject="Reset your PaySplit password",
            body=(
                "Use this password reset token to reset your PaySplit password: "
                f"{raw_token}"
            ),
        ),
    )


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    now = datetime.now(UTC)
    token = db.scalar(
        select(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == _token_hash(raw_token),
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .with_for_update()
    )
    if token is None:
        raise InvalidAuthTokenError

    user = db.scalar(
        select(User).where(User.id == token.user_id).with_for_update()
    )
    if user is None or not user.is_active:
        raise InvalidAuthTokenError

    user.password_hash = hash_password(new_password)
    user.auth_token_version += 1
    token.used_at = now
    db.commit()


def invalidate_user_tokens(db: Session, user: User) -> None:
    user.auth_token_version += 1
    db.commit()


def _find_user_id_by_email(db: Session, email: str) -> uuid.UUID | None:
    return db.scalar(select(User.id).where(User.email == email))


def _is_email_unique_violation(exc: IntegrityError) -> bool:
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None)

    if sqlstate is not None and sqlstate != "23505":
        return False

    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None) if diag is not None else None

    if constraint in {"ix_users_email", "uq_users_email"}:
        return True

    message = str(orig)
    return "ix_users_email" in message or "uq_users_email" in message
