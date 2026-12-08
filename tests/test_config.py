from app.core.config import Settings


def test_postgresql_url_is_normalized_to_psycopg_driver():
    settings = Settings(
        database_url="postgresql://user:password@localhost:5432/paysplit",
        _env_file=None,
    )

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:password@localhost:5432/paysplit"
    )


def test_postgres_url_is_normalized_to_psycopg_driver():
    settings = Settings(
        database_url="postgres://user:password@localhost:5432/paysplit",
        _env_file=None,
    )

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:password@localhost:5432/paysplit"
    )


def test_explicit_psycopg_url_is_unchanged():
    url = "postgresql+psycopg://user:password@localhost:5432/paysplit"
    settings = Settings(database_url=url, _env_file=None)

    assert settings.sqlalchemy_database_url == url
