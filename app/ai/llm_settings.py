"""Local LLM selection (Ollama): chosen model (stored setting) and what Ollama reports about it.

The model is a stored setting (app_settings) so it can be changed from the Analysis tab without
restarting; `LLM_MODEL` in private/.env is only the default. Any model installed in Ollama can be used:
`capabilities()` reads what it supports (thinking mode, context length) so that the requests
adapt to it instead of assuming the default small model.
"""

import logging

import requests
from sqlalchemy.orm import Session

from app.config import LLM_MODEL, LLM_URL
from app.db.database import SessionLocal
from app.db.models import AppSetting

log = logging.getLogger(__name__)

MODEL_SETTING = "llm_model"

_active: str | None = None  # in-memory copy of the setting (read at the first use)
_capabilities: dict[str, dict] = {}


def active_model() -> str:
    """Model used by the analysis and the chat: stored setting, otherwise LLM_MODEL;
    empty string when none has been chosen."""
    global _active
    if _active is None:
        with SessionLocal() as db:
            row = db.get(AppSetting, MODEL_SETTING)
            _active = row.value if row and row.value else LLM_MODEL
    return _active


def set_model(db: Session, name: str) -> str:
    """Store the model to use. The caller checks that it is installed."""
    global _active
    db.merge(AppSetting(key=MODEL_SETTING, value=name))
    db.commit()
    _active = name
    return name


def installed_models() -> list[dict] | None:
    """Models downloaded in Ollama: [{"name", "size_gb"}]; None if the server is unreachable."""
    try:
        r = requests.get(f"{LLM_URL}/api/tags", timeout=3)
        r.raise_for_status()
        models = r.json().get("models", [])
    except (requests.RequestException, ValueError):
        return None
    return sorted(
        ({"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1)} for m in models),
        key=lambda m: m["name"],
    )


def is_installed(name: str, models: list[dict]) -> bool:
    names = {m["name"] for m in models}
    return name in names or f"{name}:latest" in names


def capabilities(model: str) -> dict:
    """{"thinking": bool, "context": int | None} from Ollama's /api/show (cached per model).
    Unknown (older Ollama, server error): no thinking mode, no context limit."""
    if model in _capabilities:
        return _capabilities[model]
    info = {"thinking": False, "context": None}
    if not model:
        return info
    try:
        r = requests.post(f"{LLM_URL}/api/show", json={"model": model}, timeout=5)
        r.raise_for_status()
        data = r.json()
        info["thinking"] = "thinking" in (data.get("capabilities") or [])
        for key, value in (data.get("model_info") or {}).items():
            if key.endswith(".context_length") and isinstance(value, int):
                info["context"] = value
    except (requests.RequestException, ValueError):
        return info  # not cached: retried at the next call
    _capabilities[model] = info
    return info
