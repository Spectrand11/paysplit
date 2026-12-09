import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.core.security import verify_password
from app.models.auth_tokens import EmailVerificationToken, PasswordResetToken
from app.models.user import User
from app.providers.email import EmailMessage, EmailDeliveryError, get_email_sender

PASSWORD = "correct horse battery staple"


def post_register(client, **overrides):
    payload = {
        "email": "new.user@example.com",
        "password": PASSWORD,
        "full_name": "New User",
    }
    payload.update(overrides)
    return client.post("/auth/register", json=payload)


class CapturingEmailSender:
    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []
        self.fail = False

    def send(self, message: EmailMessage) -> None:
        if self.fail:
            raise EmailDeliveryError("delivery failed")
        self.messages.append(message)


@pytest.fixture
def email_sender(client):
    sender = CapturingEmailSender()
    client.app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    client.app.dependency_overrides.clear()


def email_token(sender: CapturingEmailSender) -> str:
    match = re.search(r":\s*(\S+)\s*$", sender.messages[-1].body)
    assert match is not None
    return match.group(1)


def test_registration_succeeds_and_normalizes_email(
    client, db_session, override_database
):
    override_database(db_session)

    response = post_register(
        client,
        email="  New.User@Example.COM  ",
        full_name="  New User  ",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new.user@example.com"
    assert body["full_name"] == "New User"
    assert body["is_active"] is True
    assert body["is_verified"] is False
    assert body["id"]
    assert body["created_at"]

    user = db_session.scalar(
        select(User).where(User.email == "new.user@example.com")
    )
    assert user is not None
    assert user.email == "new.user@example.com"


def test_password_is_hashed_with_argon2id_and_verifiable(
    client, db_session, override_database
):
    override_database(db_session)

    response = post_register(client)

    assert response.status_code == 201

    user = db_session.scalar(
        select(User).where(User.email == "new.user@example.com")
    )
    assert user is not None
    assert user.password_hash != PASSWORD
    assert user.password_hash.startswith("$argon2id$")
    assert verify_password(PASSWORD, user.password_hash) is True
    assert verify_password("wrong password", user.password_hash) is False


def test_duplicate_email_returns_409(client, db_session, override_database):
    override_database(db_session)

    first = post_register(client, email="First.User@Example.com")
    second = post_register(client, email="  first.user@example.com  ")

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "email_already_registered"
    assert db_session.scalar(select(func.count()).select_from(User)) == 1


def test_duplicate_database_violation_returns_409(
    client, db_session, override_database, monkeypatch
):
    override_database(db_session)

    first = post_register(client, email="race@example.com")
    assert first.status_code == 201

    monkeypatch.setattr(
        "app.services.auth._find_user_id_by_email",
        lambda db, email: None,
    )

    response = post_register(client, email="race@example.com")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_already_registered"
    assert db_session.scalar(select(func.count()).select_from(User)) == 1


def test_invalid_email_returns_422(client, db_session, override_database):
    override_database(db_session)

    response = post_register(client, email="not-an-email")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("missing_field", ["email", "full_name"])
def test_missing_required_field_does_not_expose_password(client, missing_field):
    payload = {
        "email": "new.user@example.com",
        "password": PASSWORD,
        "full_name": "New User",
    }
    payload.pop(missing_field)

    response = client.post("/auth/register", json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert all("input" not in detail for detail in error["details"])
    assert PASSWORD not in response.text


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_password_length_validation(
    client, db_session, override_database, password
):
    override_database(db_session)

    response = post_register(client, password=password)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert all("input" not in detail for detail in error["details"])


@pytest.mark.parametrize("password", ["x" * 8, "x" * 128])
def test_password_length_boundaries_are_accepted(
    client, db_session, override_database, password
):
    override_database(db_session)

    response = post_register(client, password=password)

    assert response.status_code == 201

    user = db_session.scalar(
        select(User).where(User.email == "new.user@example.com")
    )
    assert user is not None
    assert verify_password(password, user.password_hash) is True


def test_empty_full_name_returns_422(client, db_session, override_database):
    override_database(db_session)

    response = post_register(client, full_name="   ")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_response_does_not_expose_password_hash(
    client, db_session, override_database
):
    override_database(db_session)

    response = post_register(client)

    assert response.status_code == 201
    assert "password_hash" not in response.json()


def test_email_verification_is_single_use_and_expires(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    response = post_register(client)
    assert response.status_code == 201
    token = email_token(email_sender)

    verified = client.post("/auth/verify-email", json={"token": token})
    assert verified.status_code == 200
    assert verified.json()["message"] == "Email verified successfully"

    reused = client.post("/auth/verify-email", json={"token": token})
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_verification_token"

    response = post_register(client, email="expired@example.com")
    assert response.status_code == 201
    expired_token = email_token(email_sender)
    record = db_session.scalar(
        select(EmailVerificationToken).where(
            EmailVerificationToken.token_hash.is_not(None),
        ).order_by(EmailVerificationToken.created_at.desc())
    )
    assert record is not None
    record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    expired = client.post(
        "/auth/verify-email",
        json={"token": expired_token},
    )
    assert expired.status_code == 400


def test_verification_request_is_generic_for_unknown_email(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    known = client.post(
        "/auth/verify-email/request",
        json={"email": "unknown@example.com"},
    )
    registered = post_register(client)
    assert registered.status_code == 201
    known_account = client.post(
        "/auth/verify-email/request",
        json={"email": "new.user@example.com"},
    )

    assert known.status_code == known_account.status_code == 202
    assert known.json() == known_account.json()


def test_password_reset_is_single_use_and_invalidates_old_tokens(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    assert post_register(client).status_code == 201
    login = client.post(
        "/auth/login",
        json={
            "email": "new.user@example.com",
            "password": PASSWORD,
        },
    )
    old_token = login.json()["access_token"]

    request = client.post(
        "/auth/password-reset/request",
        json={"email": "new.user@example.com"},
    )
    assert request.status_code == 202
    reset_token = email_token(email_sender)

    reset = client.post(
        "/auth/password-reset",
        json={"token": reset_token, "new_password": "new password 123"},
    )
    assert reset.status_code == 200
    assert (
        client.post(
            "/auth/password-reset",
            json={
                "token": reset_token,
                "new_password": "another password 123",
            },
        ).status_code
        == 400
    )
    assert (
        client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {old_token}"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/auth/login",
            json={
                "email": "new.user@example.com",
                "password": "new password 123",
            },
        ).status_code
        == 200
    )


def test_password_reset_request_is_generic_for_unknown_email(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    unknown = client.post(
        "/auth/password-reset/request",
        json={"email": "unknown@example.com"},
    )
    registered = post_register(client)
    assert registered.status_code == 201
    known = client.post(
        "/auth/password-reset/request",
        json={"email": "new.user@example.com"},
    )
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()


def test_expired_password_reset_token_is_rejected(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    assert post_register(client).status_code == 201
    request = client.post(
        "/auth/password-reset/request",
        json={"email": "new.user@example.com"},
    )
    assert request.status_code == 202
    token = email_token(email_sender)
    record = db_session.scalar(
        select(PasswordResetToken)
        .order_by(PasswordResetToken.created_at.desc())
    )
    assert record is not None
    record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    response = client.post(
        "/auth/password-reset",
        json={"token": token, "new_password": "new password 123"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_password_reset_token"


def test_unverified_user_cannot_access_wallets(
    client,
    db_session,
    override_database,
):
    override_database(db_session)
    assert post_register(client).status_code == 201
    token = client.post(
        "/auth/login",
        json={"email": "new.user@example.com", "password": PASSWORD},
    ).json()["access_token"]
    response = client.get(
        "/wallets",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_verification_required"


def test_email_delivery_failure_does_not_reveal_account_state(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    assert post_register(client).status_code == 201
    email_sender.fail = True
    response = client.post(
        "/auth/password-reset/request",
        json={"email": "new.user@example.com"},
    )
    assert response.status_code == 202
    assert "sent" not in response.text.lower()
    assert (
        db_session.scalar(
            select(func.count()).select_from(PasswordResetToken)
        )
        == 0
    )


def test_registration_delivery_failure_does_not_leave_verification_token(
    client,
    db_session,
    override_database,
    email_sender,
):
    override_database(db_session)
    email_sender.fail = True

    response = post_register(client)

    assert response.status_code == 201
    assert (
        db_session.scalar(
            select(func.count()).select_from(EmailVerificationToken)
        )
        == 0
    )
