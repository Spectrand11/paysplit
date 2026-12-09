from app.core.config import Settings
import pytest
from pydantic import ValidationError

JWT_SECRET_KEY = "test-jwt-secret-key-that-is-at-least-32-characters"


def test_postgresql_url_is_normalized_to_psycopg_driver():
    settings = Settings(
        database_url="postgresql://user:password@localhost:5432/paysplit",
        jwt_secret_key=JWT_SECRET_KEY,
        _env_file=None,
    )

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:password@localhost:5432/paysplit"
    )


def test_postgres_url_is_normalized_to_psycopg_driver():
    settings = Settings(
        database_url="postgres://user:password@localhost:5432/paysplit",
        jwt_secret_key=JWT_SECRET_KEY,
        _env_file=None,
    )

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:password@localhost:5432/paysplit"
    )


def test_explicit_psycopg_url_is_unchanged():
    url = "postgresql+psycopg://user:password@localhost:5432/paysplit"
    settings = Settings(
        database_url=url,
        jwt_secret_key=JWT_SECRET_KEY,
        _env_file=None,
    )

    assert settings.sqlalchemy_database_url == url


def test_salary_payment_simulation_cannot_be_enabled_in_production():
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            salary_payment_simulation_enabled=True,
            salary_payment_simulation_token="x" * 40,
            database_url="postgresql+psycopg://user:pass@localhost/db",
            jwt_secret_key="y" * 40,
            _env_file=None,
        )
