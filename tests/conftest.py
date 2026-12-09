import os
import uuid

from dotenv import load_dotenv
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

load_dotenv()
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://paysplit:paysplit@localhost:5432/paysplit_test",
)
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-jwt-secret-key-that-is-at-least-32-characters",
)
os.environ["ENVIRONMENT"] = "test"
os.environ["SALARY_PAYMENT_SIMULATION_ENABLED"] = "true"
os.environ["SALARY_PAYMENT_SIMULATION_TOKEN"] = (
    "test-salary-provider-token-at-least-32-characters"
)

from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.models import Base


class StubSession:
    def execute(self, statement):
        return None


class FailingSession:
    def execute(self, statement):
        raise RuntimeError("database unavailable")


def override_db(session):
    def dependency():
        yield session

    return dependency


@pytest.fixture
def client():
    application = create_app()
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture
def api(client, db_session, override_database):
    override_database(db_session)
    return client


@pytest.fixture
def stub_session():
    return StubSession()


@pytest.fixture
def failing_session():
    return FailingSession()


@pytest.fixture
def override_database(client):
    application = client.app

    def apply(session):
        application.dependency_overrides[get_db] = override_db(session)

    yield apply

    application.dependency_overrides.clear()


@pytest.fixture
def db_session():
    settings = get_settings()
    schema = f"test_paysplit_{uuid.uuid4().hex}"

    admin_engine = create_engine(
        settings.sqlalchemy_database_url,
        poolclass=NullPool,
    )
    test_engine = None
    session = None

    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))

        test_engine = create_engine(
            settings.sqlalchemy_database_url,
            poolclass=NullPool,
            execution_options={"schema_translate_map": {None: schema}},
        )

        Base.metadata.create_all(bind=test_engine)
        testing_session = sessionmaker(
            bind=test_engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )
        session = testing_session()

        yield session
    finally:
        if session is not None:
            session.close()

        if test_engine is not None:
            test_engine.dispose()

        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))

        admin_engine.dispose()
