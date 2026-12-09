import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token
from app.models.user import User

PASSWORD = "correct horse battery staple"
EMAIL = "login.user@example.com"


def register_user(client, *, email=EMAIL, password=PASSWORD):
    return client.post(
        "/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Login User",
        },
    )


def login(client, *, email=EMAIL, password=PASSWORD):
    return client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def registered_user(client, db_session, override_database):
    override_database(db_session)

    response = register_user(client)
    assert response.status_code == 201

    user = db_session.scalar(select(User).where(User.email == EMAIL))
    assert user is not None
    return user


def test_login_returns_access_token(client, registered_user):
    response = login(client, email="  LOGIN.USER@Example.COM  ")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == get_settings().access_token_expire_minutes * 60
    assert PASSWORD not in response.text
    assert "password_hash" not in response.text

    payload = decode_access_token(body["access_token"])
    assert payload["sub"] == str(registered_user.id)
    assert isinstance(payload["iat"], int)
    assert isinstance(payload["exp"], int)
    assert payload["exp"] > payload["iat"]


def test_logout_invalidates_existing_access_token(client, registered_user):
    token = login(client).json()["access_token"]
    logout = client.post("/auth/logout", headers=auth_header(token))
    assert logout.status_code == 200

    response = client.get("/auth/me", headers=auth_header(token))
    assert response.status_code == 401


def test_login_rejects_incorrect_password(client, registered_user):
    response = login(client, password="wrong password")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    assert response.json()["error"]["message"] == "Invalid email or password"
    assert "wrong password" not in response.text
    assert PASSWORD not in response.text


def test_login_rejects_unknown_email_like_incorrect_password(
    client, registered_user
):
    wrong_password = login(client, password="wrong password")
    unknown_email = login(client, email="unknown.user@example.com")

    assert unknown_email.status_code == 401
    assert unknown_email.json() == wrong_password.json()
    assert PASSWORD not in unknown_email.text


def test_login_rejects_inactive_account(
    client, db_session, registered_user
):
    registered_user.is_active = False
    db_session.commit()

    response = login(client)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    assert PASSWORD not in response.text


def test_login_validation_does_not_echo_password(client):
    password = "x" * 129

    response = client.post(
        "/auth/login",
        json={"email": EMAIL, "password": password},
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert all("input" not in detail for detail in error["details"])
    assert password not in response.text


def test_valid_token_accesses_protected_endpoint(client, registered_user):
    login_response = login(client)
    token = login_response.json()["access_token"]

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(registered_user.id)
    assert body["email"] == EMAIL
    assert body["full_name"] == "Login User"
    assert "password_hash" not in body


def test_missing_token_is_rejected(client):
    response = client.get("/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_malformed_token_is_rejected(client):
    response = client.get(
        "/auth/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_expired_token_is_rejected(client):
    token, _ = create_access_token(
        uuid.uuid4(),
        expires_delta=timedelta(seconds=-1),
    )

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_token_with_invalid_signature_is_rejected(client):
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        "wrong-signing-secret-that-is-not-configured",
        algorithm="HS256",
    )

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_token_for_inactive_user_is_rejected(
    client, db_session, registered_user
):
    registered_user.is_active = False
    db_session.commit()
    token, _ = create_access_token(registered_user.id)

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_token_for_deleted_user_is_rejected(
    client, db_session, registered_user
):
    token = login(client).json()["access_token"]

    db_session.delete(registered_user)
    db_session.commit()

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"


def test_token_for_nonexistent_user_is_rejected(
    client, db_session, override_database
):
    override_database(db_session)
    token, _ = create_access_token(uuid.uuid4())

    response = client.get("/auth/me", headers=auth_header(token))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authentication"
