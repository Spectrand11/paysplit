import os

from dotenv import load_dotenv
from fastapi.testclient import TestClient
import pytest

load_dotenv()
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://paysplit:paysplit@localhost:5432/paysplit_test",
)

from app.db.session import get_db
from app.main import create_app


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
