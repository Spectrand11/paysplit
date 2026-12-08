from sqlalchemy import text
from sqlalchemy.orm import Session


def database_is_ready(db: Session) -> bool:
    db.execute(text("SELECT 1"))
    return True
