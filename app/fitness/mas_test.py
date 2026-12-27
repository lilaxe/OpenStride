"""MAS tests: a run tagged by the runner (activity window) measures the MAS, by a rule that depends on the test.

- A test run for a time gives the best distance covered in that time, a test over a distance the best time: average
  speed / share of MAS held. 6 min: 100 % (time to exhaustion at MAS, Billat). 12 min: 97 %, between the 6 min and the
  5 km (order of magnitude of Péronnet & Thibault 1989) [INF]. 5 km: the share used for races (app.fitness.vdot).
- VAMEVAL and the other tests: the MAS is entered, and an entered MAS always replaces the measured one.

Effect on the level (app.fitness.cache): the estimate of the last runs is scaled so that it equals the test on its day,
then keeps following the runs. The correction is whole for FULL_WEEKS, then fades until END_WEEKS [INF]. Only the latest
test counts. The manual calibration is paused while the correction is whole, then comes back as it fades: the two shares
always add up to one correction.

Stored in activity_feedback (mas_test, mas_test_kmh): a sync never rewrites that table.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityFeedback
from app.fitness.vdot import RACE_PCT_MAS

FULL_WEEKS = 8
END_WEEKS = 26
MAS_RANGE = (6.0, 26.0)  # km/h, as in the Workouts tab
TEST_TYPES = ("Run", "VirtualRun", "Workout")  # "Workout": treadmill


@dataclass(frozen=True)
class Protocol:
    """How a test gives the MAS: `seconds` or `metres` read on the recording, at `share` of MAS; neither: entered."""

    label: str
    rule: str
    seconds: int | None = None
    metres: int | None = None
    share: float = 1.0


PROTOCOLS = {
    "half_cooper": Protocol("Half-Cooper (6 min)", "distance in 6 min × 10", seconds=360),
    "cooper": Protocol("Cooper (12 min)", "average speed ÷ 0.97", seconds=720, share=0.97),
    "5k": Protocol("5 km all-out", "average speed ÷ 0.95", metres=5000, share=dict(RACE_PCT_MAS)[5.0]),
    "vameval": Protocol("VAMEVAL", "speed of the last stage completed"),
    "other": Protocol("Other test", "MAS given by the test"),
}


@dataclass(frozen=True)
class MasTest:
    """Test run on `day`, with the MAS it gave."""

    day: date
    key: str
    mas: float
    activity_id: int

    def weight(self, today: date) -> float:
        """Share of the correction still applied on `today`: 1, then down to 0 (0 before the test)."""
        weeks = (today - self.day).days / 7
        if weeks < 0:
            return 0.0
        return max(0.0, min(1.0, (END_WEEKS - weeks) / (END_WEEKS - FULL_WEEKS)))


def history(db: Session, until: date) -> list[MasTest]:
    """Tests up to `until`, oldest first."""
    rows = (db.query(Activity.start_date_local, ActivityFeedback.mas_test, ActivityFeedback.mas_test_kmh, Activity.id)
            .join(ActivityFeedback, ActivityFeedback.activity_id == Activity.id)
            .filter(ActivityFeedback.mas_test.isnot(None), ActivityFeedback.mas_test_kmh.isnot(None),
                    Activity.type.in_(TEST_TYPES),
                    Activity.start_date_local < datetime.combine(until + timedelta(days=1), datetime.min.time()))
            .order_by(Activity.start_date_local))
    return [MasTest(start.date(), key, mas, id_) for start, key, mas, id_ in rows if key in PROTOCOLS]


def active(tests: list[MasTest], day: date) -> MasTest | None:
    """Latest test known on `day` (`tests` by date), None once its correction has faded."""
    known = [t for t in tests if t.day <= day]
    return known[-1] if known and known[-1].weight(day) > 0 else None


def current(db: Session, day: date | None = None) -> MasTest | None:
    """Test that corrects the level on `day`."""
    day = day or date.today()
    return active(history(db, day), day)


def corrected(test: MasTest, day: date, estimate: float | None, on_test_day: float | None) -> float:
    """MAS on `day` from the uncorrected estimates of that day and of the test day (None: not enough runs)."""
    if estimate is None:
        return test.mas
    target = estimate * test.mas / on_test_day if on_test_day else test.mas
    return estimate + test.weight(day) * (target - estimate)
