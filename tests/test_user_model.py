import time
import uuid

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.models.user import User


def test_user_creation_applies_defaults_and_normalizes_email(db_session):
    user = User(
        email="  Test.User@Example.COM  ",
        password_hash="hashed-password",
        full_name="Test User",
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    assert isinstance(user.id, uuid.UUID)
    assert user.email == "test.user@example.com"
    assert user.is_active is True
    assert user.is_verified is False
    assert user.created_at is not None
    assert user.updated_at is not None
    assert user.created_at.tzinfo is not None
    assert user.updated_at.tzinfo is not None


def test_email_uniqueness_is_enforced_by_postgresql(db_session):
    first = User(
        email="duplicate@example.com",
        password_hash="hashed-password",
        full_name="First User",
    )
    second = User(
        email="  DUPLICATE@example.com ",
        password_hash="hashed-password",
        full_name="Second User",
    )

    db_session.add(first)
    db_session.commit()

    db_session.add(second)
    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_database_defaults_are_applied_without_orm_defaults(db_session):
    user_id = uuid.uuid4()

    db_session.execute(
        insert(User).values(
            id=user_id,
            email="database.defaults@example.com",
            password_hash="hashed-password",
            full_name="Database Defaults",
        )
    )
    db_session.commit()

    user = db_session.scalar(select(User).where(User.id == user_id))

    assert user is not None
    assert user.is_active is True
    assert user.is_verified is False
    assert user.created_at is not None
    assert user.updated_at is not None


def test_updated_at_changes_when_user_is_updated(db_session):
    user = User(
        email="timestamps@example.com",
        password_hash="hashed-password",
        full_name="Timestamp User",
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    created_at = user.created_at
    original_updated_at = user.updated_at

    time.sleep(0.01)
    user.full_name = "Timestamp User Updated"
    db_session.commit()
    db_session.refresh(user)
    

    assert user.created_at == created_at
    assert user.updated_at > original_updated_at
