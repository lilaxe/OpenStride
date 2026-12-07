"""Declarative base of the SQLAlchemy tables (app.db.models), apart from the engine (app.db.database)."""

from sqlalchemy.orm import declarative_base

Base = declarative_base()
