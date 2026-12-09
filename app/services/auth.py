import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.domain.emails import normalize_email
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest

_DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-timing")


class EmailAlreadyRegisteredError(Exception):
    pass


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
