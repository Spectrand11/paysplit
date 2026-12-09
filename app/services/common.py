from enum import Enum
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def commit_or_raise_duplicate(
    db: Session,
    error_type: type[Exception],
) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(
            exc.orig,
            "pgcode",
            None,
        )
        if sqlstate == "23505":
            raise error_type from exc
        raise


def apply_enum_updates(entity: Any, updates: dict[str, Any]) -> None:
    for field, value in updates.items():
        setattr(entity, field, value.value if isinstance(value, Enum) else value)
