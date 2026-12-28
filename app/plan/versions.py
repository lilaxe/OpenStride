"""Versions of a saved plan: update history, comparison, rollback.

Model: each version (saved_plan_versions table) keeps the generated plan (`payload_json`) AND
the schedule changes (`overrides_json`) at that time. The most recent one is the current
version, copied into SavedPlan (read by the display). Linear history:
- plan creation -> v1; plan existing before versions -> v1 "migration" on first access;
- "Update" (completed runs, generation options, tuning) -> new version if the displayed plan changes (otherwise the current
  version is simply realigned, without a new entry);
- new run, level or endurance of the Analysis tab (saved.follow) -> new "automatic" version if the displayed plan
  changes; only the last MAX_AUTOMATIC of them are kept, so that they do not push out the versions made by hand;
- "Restore" an old version -> new version, copy of the old one (nothing is
  lost: a rollback can itself be rolled back);
- schedule changes (drag and drop, workout type) are stored in the
  current version, without creating a version: an update or a restore carries them over.
Beyond MAX_VERSIONS, the oldest are deleted (never the current version). Old versions can
also be deleted by hand, one by one or all at once (the current version is always kept), and the
kept versions numbered again from 1 (renumber).

The comparison (plan_diff) is on the plan as displayed (changes applied), from
the current week: volume per week (km, km-effort of a trail week), changed workouts, level (VDOT), adaptations.
"""

import json
from collections import Counter
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session, defer

from app.db.models import SavedPlan, SavedPlanVersion
from app.plan import effort as ef
from app.plan import overrides as ov

MAX_VERSIONS = 20
MAX_AUTOMATIC = 5
KM_CHANGE_MIN = 2  # km gap of a week below which it is not reported
MAX_KM_GROUPS = 3  # groups of weeks mentioned in the summary of an update

KIND_CREATED, KIND_MIGRATED, KIND_UPDATED, KIND_RESTORED = "creation", "migration", "update", "restore"
KIND_AUTOMATIC = "automatic"


def version_dict(v: SavedPlanVersion, head_number: int | None = None) -> dict:
    return {"id": v.id, "number": v.number, "kind": v.kind, "summary": v.summary,
            "created_at": v.created_at.isoformat(timespec="seconds"),
            "computed_at": v.computed_at.isoformat(timespec="seconds"),
            "details": json.loads(v.details_json) if v.details_json else None,
            "has_overrides": not ov.is_empty(json.loads(v.overrides_json or "null")),
            "current": head_number is not None and v.number == head_number}


def head(db: Session, row: SavedPlan) -> SavedPlanVersion:
    """Current version of the plan; a plan saved before versions becomes its v1."""
    v = (db.query(SavedPlanVersion).options(defer(SavedPlanVersion.payload_json)).filter(SavedPlanVersion.plan_id == row.id)
         .order_by(SavedPlanVersion.number.desc()).first())
    if v:
        return v
    return add(db, row, KIND_MIGRATED, "Initial version (plan existing before the version history)",
               row.payload_json, row.overrides_json, computed_at=row.updated_at, created_at=row.updated_at)


def add(db: Session, row: SavedPlan, kind: str, summary: str, payload_json: str, overrides_json: str | None,
        details: dict | None = None, computed_at: datetime | None = None,
        created_at: datetime | None = None) -> SavedPlanVersion:
    """New current version: copied into the plan; old versions pruned."""
    now = datetime.now()
    last = (db.query(SavedPlanVersion.number).filter(SavedPlanVersion.plan_id == row.id)
            .order_by(SavedPlanVersion.number.desc()).first())
    v = SavedPlanVersion(plan_id=row.id, number=(last[0] if last else 0) + 1, kind=kind, summary=summary,
                         details_json=json.dumps(details) if details else None, payload_json=payload_json,
                         overrides_json=overrides_json, created_at=created_at or now, computed_at=computed_at or now)
    db.add(v)
    row.payload_json, row.overrides_json, row.updated_at = payload_json, overrides_json, now
    db.flush()
    kept = (db.query(SavedPlanVersion).options(defer(SavedPlanVersion.payload_json))
            .filter(SavedPlanVersion.plan_id == row.id).order_by(SavedPlanVersion.number.desc()))
    for o in kept.filter(SavedPlanVersion.kind == KIND_AUTOMATIC).offset(MAX_AUTOMATIC).all():
        db.delete(o)
    db.flush()
    for o in kept.offset(MAX_VERSIONS).all():
        db.delete(o)
    db.commit()
    return v


def list_versions(db: Session, row: SavedPlan) -> list[dict]:
    rows = (db.query(SavedPlanVersion).options(defer(SavedPlanVersion.payload_json)).filter(SavedPlanVersion.plan_id == row.id)
            .order_by(SavedPlanVersion.number.desc()).all())
    if not rows:
        rows = [head(db, row)]  # migrate a legacy plan with no version yet
    return [version_dict(v, rows[0].number) for v in rows]


def delete_version(db: Session, row: SavedPlan, v: SavedPlanVersion) -> bool:
    """Delete an old version; False (nothing deleted) if it is the current version."""
    if v.number == head(db, row).number:
        return False
    db.delete(v)
    db.commit()
    return True


def delete_old(db: Session, row: SavedPlan) -> int:
    """Delete every version except the current one; returns the number deleted."""
    current = head(db, row)
    n = (db.query(SavedPlanVersion)
         .filter(SavedPlanVersion.plan_id == row.id, SavedPlanVersion.id != current.id)
         .delete(synchronize_session=False))
    db.commit()
    return n


def renumber(db: Session, row: SavedPlan) -> int:
    """Number the kept versions again from 1 (oldest = v1, current = vN); nothing is deleted.
    Returns the number of the current version. Two passes: the (plan_id, number) pair stays unique."""
    head(db, row)
    rows = (db.query(SavedPlanVersion).options(defer(SavedPlanVersion.payload_json)).filter(SavedPlanVersion.plan_id == row.id)
            .order_by(SavedPlanVersion.number.asc()).all())
    for v in rows:
        v.number = -v.number
    db.flush()
    new = {-v.number: i for i, v in enumerate(rows, start=1)}  # old number -> new number
    for v in rows:
        v.number = new[-v.number]
        # a restore names the version it copied: the reference follows the new numbering
        details = json.loads(v.details_json) if v.details_json else None
        old = (details or {}).get("restored_from")
        if old in new:
            details["restored_from"] = new[old]
            v.details_json = json.dumps(details)
            v.summary = v.summary.replace(f"Restored v{old} ", f"Restored v{new[old]} ", 1)
        elif old is not None:  # copied version since deleted: its old number would name another one
            details["restored_from"] = None
            v.details_json = json.dumps(details)
            v.summary = v.summary.replace(f"Restored v{old} ", "Restored a deleted version ", 1)
    db.commit()
    return len(rows)


def delete_all(db: Session, plan_id: int) -> None:
    db.query(SavedPlanVersion).filter(SavedPlanVersion.plan_id == plan_id).delete()


# --- Comparaison ------------------------------------------------------------------------------

def _signature(day: dict) -> list[tuple]:
    """What makes two workouts different: also where they climb and, to 10 m, how much."""
    return [(s["kind"], s.get("id"), round(s.get("total_km") or 0), s.get("means"), round((s.get("gain_m") or 0) / 10)) for s in day["sessions"]]


def _changes(before: list[tuple], after: list[tuple]) -> int:
    """Workouts of a day changed, added or removed."""
    old, new = Counter(before), Counter(after)
    return max(sum((old - new).values()), sum((new - old).values()), int(before != after))


def _session_line(s: dict) -> dict:
    """What the athlete sees of a workout, for the detailed comparison of a week."""
    return {"kind": s["kind"], "name": s.get("name"), "id": s.get("id"), "km": s.get("total_km"),
            "text": s.get("total_text"), "gain_m": s.get("gain_m")}


def _days_detail(a: dict | None, b: dict | None, today: date) -> list[dict]:
    """Day by day workouts of a week before / after (days from today), with the days counted as changed."""
    old_days = {d["date"]: d for d in (a or {}).get("days", [])}
    new_days = {d["date"]: d for d in (b or {}).get("days", [])}
    out = []
    for day in sorted(set(old_days) | set(new_days)):
        if day < today.isoformat():
            continue
        x, y = old_days.get(day), new_days.get(day)
        out.append({"date": day, "before": [_session_line(s) for s in x["sessions"]] if x else [],
                    "after": [_session_line(s) for s in y["sessions"]] if y else [],
                    "changed": bool(x and y and _signature(x) != _signature(y))})
    return out


def week_ranges(indices: list[int]) -> str:
    """[8, 9, 10, 12] -> "W8-W10, W12"."""
    parts, start, prev = [], None, None
    for i in indices + [None]:
        if start is not None and (i is None or i != prev + 1):
            parts.append(f"W{start}" if start == prev else f"W{start}-W{prev}")
            start = None
        if i is not None and start is None:
            start = i
        prev = i
    return ", ".join(parts)


def _num(x: float) -> str:
    return f"{x:g}"


def _km_groups(weeks: list[dict]) -> list[str]:
    """Consecutive weeks changed in the same direction: "W8-W10 volume −20 %"; the
    MAX_KM_GROUPS largest gaps, in plan order."""
    groups: list[list[dict]] = []
    for w in weeks:
        if not w["before_km"] or w["after_km"] is None or abs(w["after_km"] - w["before_km"]) < KM_CHANGE_MIN:
            continue
        up = w["after_km"] > w["before_km"]
        last = groups[-1][-1] if groups else None
        if last and last["index"] == w["index"] - 1 and (last["after_km"] > last["before_km"]) == up:
            groups[-1].append(w)
        else:
            groups.append([w])
    biggest = sorted(groups, key=lambda g: -abs(sum(w["after_km"] - w["before_km"] for w in g)))[:MAX_KM_GROUPS]
    out = []
    for g in groups:
        if g not in biggest:
            continue
        before, after = sum(w["before_km"] for w in g), sum(w["after_km"] for w in g)
        pct = round((after - before) / before * 100)
        out.append(f"{week_ranges([w['index'] for w in g])} volume {'+' if pct >= 0 else '−'}{abs(pct)} %")
    others = sum(len(g) for g in groups if g not in biggest)
    if others:
        out.append(f"{others} other week{'s' if others > 1 else ''} adjusted")
    return out


def _weeks_diff(old: dict, new: dict, today: date) -> list[dict]:
    """Weeks to come whose volume or sessions differ."""
    current_monday = _monday_of(today)
    old_weeks = {w["monday"]: w for w in old["plan"]["weeks"]}
    new_weeks = {w["monday"]: w for w in new["plan"]["weeks"]}
    weeks = []
    for monday in sorted(m for m in {*old_weeks, *new_weeks} if m >= current_monday):
        a, b = old_weeks.get(monday), new_weeks.get(monday)
        before = ef.volume(old["plan"], a) if a else None
        after = ef.volume(new["plan"], b) if b else None
        old_days = {d["date"]: _signature(d) for d in a["days"]} if a else {}
        sessions = sum(_changes(old_days[d["date"]], _signature(d)) for d in (b["days"] if b else [])
                       if d["date"] >= today.isoformat() and d["date"] in old_days)
        if before != after or sessions:
            weeks.append({"index": (b or a)["index"], "monday": monday, "before_km": before, "after_km": after,
                          "sessions_changed": sessions, "phase": (b or a)["phase"],
                          "days": _days_detail(a, b, today)})
    return weeks


def phase_changes(old: dict, new: dict, today: date) -> str:
    """Weeks to come gained or lost by each phase ("+1 base, +3 build"), empty when none."""
    now = _monday_of(today)
    before, after = (Counter(w["phase"] for w in p["plan"]["weeks"] if w["monday"] >= now) for p in (old, new))
    gaps = [(after[k] - before[k], k) for k in dict.fromkeys([*after, *before]) if after[k] != before[k]]
    return ", ".join(f"{'+' if n > 0 else '−'}{abs(n)} {k}" for n, k in gaps)


def _trajectory_texts(old: dict, new: dict, today: date) -> list[str]:
    """Adaptations of the progression made since the old plan."""
    before, after = old["plan"].get("trajectory") or {}, new["plan"].get("trajectory") or {}
    parts = []
    for adj in (after.get("adjustments") or [])[len(before.get("adjustments") or []):]:
        if adj.get("kind") == "down":
            parts.append(f"volume adapted downwards from W{adj['from_week']} "
                         f"(done {round(adj['done_ratio'] * 100)} % of planned)")
        elif adj.get("kind") == "date":
            parts.append(f"race date changed: {phase_changes(old, new, today) or 'same number of weeks'}")
    if after and not before:
        parts.append("plan recomputed with the current generator (progression frozen from now on)")
    return parts


def _summary_texts(weeks: list[dict], sessions: int, vdot_before: float | None, vdot_after: float | None) -> list[str]:
    """Volumes, weeks, paces and workouts changed."""
    parts = _km_groups(weeks)
    added = sum(1 for w in weeks if w["before_km"] is None)
    removed = sum(1 for w in weeks if w["after_km"] is None)
    if added:
        parts.append(f"{added} week{'s' if added > 1 else ''} added")
    if removed:
        parts.append(f"{removed} week{'s' if removed > 1 else ''} removed")
    if vdot_before and vdot_after and round(vdot_before, 1) != round(vdot_after, 1):
        parts.append(f"VDOT {_num(round(vdot_before, 1))} → {_num(round(vdot_after, 1))}")
    if sessions:
        parts.append(f"{sessions} workout{'s' if sessions > 1 else ''} changed")
    return parts


def _monday_of(day: date) -> str:
    return (day - timedelta(days=day.weekday())).isoformat()


def plan_diff(old: dict, new: dict, today: date) -> dict:
    """Differences between two displayed plans (payloads), from the current week to the race. `before_km` and `after_km`
    are in the `unit` of the plan: km-effort for a trail (app.plan.effort)."""
    weeks = _weeks_diff(old, new, today)
    sessions = sum(w["sessions_changed"] for w in weeks)
    vdot_before, vdot_after = old["plan"].get("vdot"), new["plan"].get("vdot")
    parts = _trajectory_texts(old, new, today) + _summary_texts(weeks, sessions, vdot_before, vdot_after)
    old_meta, new_meta = old["plan"].get("meta") or {}, new["plan"].get("meta") or {}
    diff = {
        "changed": bool(weeks) or bool(parts),
        "summary": "; ".join(parts) if parts else "no change",
        "weeks": weeks,
        "unit": "km-effort" if any(ef.is_trail_week(new["plan"], w) for w in new["plan"]["weeks"]) else "km",
        "sessions_changed": sessions,
        "vdot": {"before": vdot_before, "after": vdot_after},
        "peak_km": {when: max((ef.volume(of["plan"], w) for w in of["plan"]["weeks"] if w["monday"] >= _monday_of(today)), default=None)
                    for when, of in (("before", old), ("after", new))},  # weeks to come only, like the rest
        "mp_km_last10w": {"before": old_meta.get("mp_km_last10w"), "after": new_meta.get("mp_km_last10w")},
    }
    if "race_pace_km" in new_meta:  # 5 km / 10 km / half: race-pace km of the specific block
        diff["race_pace_km"] = {"before": old_meta.get("race_pace_km"), "after": new_meta["race_pace_km"],
                                "label": new_meta.get("race_pace_label")}
    return diff
