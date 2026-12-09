import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
JWT_REQUIRED_CLAIMS = ["sub", "iat", "exp"]

_password_hasher = PasswordHash((Argon2Hasher(),))


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password, password_hash)
    except UnknownHashError:
        return False


def create_access_token(
    subject: uuid.UUID | str,
    *,
    expires_delta: timedelta | None = None,
    token_version: int = 0,
) -> tuple[str, int]:
    settings = get_settings()
    issued_at = datetime.now(UTC)
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    expires_at = issued_at + lifetime
    payload = {
        "sub": str(subject),
        "iat": issued_at,
        "exp": expires_at,
        "ver": token_version,
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )
    expires_in = max(int((expires_at - issued_at).total_seconds()), 0)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, object]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        options={"require": [*JWT_REQUIRED_CLAIMS, "ver"]},
    )
