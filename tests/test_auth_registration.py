import pytest
from sqlalchemy import func, select

from app.core.security import verify_password
from app.models.user import User

PASSWORD = "correct horse battery staple"


def post_register(client, **overrides):
    payload = {
        "email": "new.user@example.com",
        "password": PASSWORD,
        "full_name": "New User",
    }
    payload.update(overrides)
    return client.post("/auth/register", json=payload)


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
