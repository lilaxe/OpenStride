"""SQLite engine, SQLAlchemy sessions and additive schema creation / migration."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DATABASE_URL
from app.db import models  # noqa: F401  (registers the tables on Base before create_all)
from app.db.base import Base

# timeout: a write waits up to 30 s for another to finish (sync, coach analysis and
# plan preloading write in parallel) instead of failing after 5 s ("database is locked")
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 30})

# expire_on_commit=False: attributes are still read after commit/close (API responses)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Create missing tables, then add missing columns (at startup)."""
    Base.metadata.create_all(bind=engine)
    _ensure_columns()
    _rename_legacy_vma()


def _rename_legacy_vma() -> None:
    """Saved plans written before the `vma` -> `mas` rename: rewrite the identifier in their JSON
    (settings, generated plan, schedule changes, versions). No-op once done."""
    from sqlalchemy import inspect

    tables = set(inspect(engine).get_table_names())
    targets = {"saved_plans": ("params_json", "payload_json", "overrides_json"),
               "saved_plan_versions": ("payload_json", "overrides_json", "details_json")}
    with engine.begin() as conn:
        for table, columns in targets.items():
            if table not in tables:
                continue
            for column in columns:
                conn.exec_driver_sql(
                    f"UPDATE \"{table}\" SET \"{column}\" = REPLACE(\"{column}\", 'vma', 'mas') "
                    f"WHERE \"{column}\" LIKE '%vma%'")


def _ensure_columns() -> None:
    """Add the model columns missing from already existing tables.

    create_all() only creates missing tables, never a column on a table
    already there. Needed to evolve the schema (e.g. weather columns) without losing
    already synced data, without introducing Alembic for this single-user app.
    Additive only: does not handle column renames / deletions.
    """
    from sqlalchemy import inspect

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing_cols:
                continue
            col_type = column.type.compile(dialect=engine.dialect)
            with engine.begin() as conn:
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}'
                )
