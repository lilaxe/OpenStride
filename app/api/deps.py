"""FastAPI dependencies shared by the routes."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db.database import SessionLocal


def get_db() -> Iterator[Session]:
    """SQLAlchemy session opened for the duration of a request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Use as a route parameter: `def route(db: DbSession): ...`
DbSession = Annotated[Session, Depends(get_db)]
