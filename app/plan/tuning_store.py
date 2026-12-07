"""Tuning of the plan generation kept in the database (app_settings table). See app.plan.tuning (registry) and app.plan.tuning_tab (validation)."""

import json

from sqlalchemy.orm import Session

from app.db.models import AppSetting
from app.plan import tuning_tab

KEY = "plan_tuning"


def load(db: Session) -> dict:
    """Overrides of the defaults (validated; a stored value that is no longer valid is ignored)."""
    row = db.get(AppSetting, KEY)
    if not row or not row.value:
        return {}
    try:
        stored = json.loads(row.value)
    except ValueError:
        return {}
    return tuning_tab.clean(stored)[0] if isinstance(stored, dict) else {}


def save(db: Session, overrides: dict) -> dict:
    """Store the validated overrides (only the values that differ from the defaults); returns them."""
    cleaned, errors = tuning_tab.clean(overrides)
    if errors:
        raise ValueError("; ".join(errors))
    db.merge(AppSetting(key=KEY, value=tuning_tab.dumps(cleaned)))
    db.commit()
    return cleaned
