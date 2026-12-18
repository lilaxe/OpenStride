"""Terrain profile kept in the database (app_settings table, JSON). See app.terrain.profile."""

import json

from sqlalchemy.orm import Session

from app.db.models import AppSetting
from app.terrain.profile import clean, default_profile

KEY = "terrain_profile"


def load(db: Session) -> dict:
    """The stored profile (validated; a stored value no longer valid falls back to the defaults field by field)."""
    row = db.get(AppSetting, KEY)
    if not row or not row.value:
        return default_profile()
    try:
        stored = json.loads(row.value)
    except ValueError:
        return default_profile()
    return clean(stored)[0]


def save(db: Session, raw: dict) -> dict:
    """Store a validated profile; raises ValueError with the validation errors."""
    profile, errors = clean(raw)
    if errors:
        raise ValueError("; ".join(errors))
    db.merge(AppSetting(key=KEY, value=json.dumps(profile, ensure_ascii=False)))
    db.commit()
    return profile


def reset(db: Session) -> dict:
    """Back to the defaults (nature terrain every day)."""
    row = db.get(AppSetting, KEY)
    if row:
        db.delete(row)
        db.commit()
    return default_profile()
