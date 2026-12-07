"""Fixed "today" for the scenarios run in a subprocess (tests/fitness/_scenario.py, tests/api/_scenario.py).

The application reads the clock through `date.today()` and `datetime.now()`; a scenario whose results depend on
the real day (week boundaries, days to a race) would change from one day to the next. Once the application is
imported, a scenario calls `freeze_app_clock()`: when OPENSTRIDE_FROZEN_DATE is set (by `run_scenario`), the
names `date` and `datetime` of the application modules are replaced by subclasses whose `today()` / `now()`
return that day (noon). The `datetime` module itself is untouched, so pydantic and SQLAlchemy keep the real types.
"""

import datetime as _dt
import os
import sys

FIXED_TODAY = _dt.date(2026, 12, 2)  # a Wednesday: the week is neither starting nor ending
ENV_VAR = "OPENSTRIDE_FROZEN_DATE"


class _InstanceOf(type):
    """The frozen classes still accept real date / datetime objects (isinstance checks of the application)."""

    def __instancecheck__(cls, obj):
        return isinstance(obj, cls.__mro__[1])


def freeze_app_clock() -> None:
    """Freeze `date.today()` and `datetime.now()` as seen by the `app` modules loaded so far (if the variable is set)."""
    frozen = os.environ.get(ENV_VAR)
    if not frozen:
        return
    real_date, real_datetime = _dt.date, _dt.datetime
    day = real_date.fromisoformat(frozen)
    noon = real_datetime.combine(day, _dt.time(12, 0))

    class FrozenDate(real_date, metaclass=_InstanceOf):
        @classmethod
        def today(cls):
            return cls(day.year, day.month, day.day)

    class FrozenDateTime(real_datetime, metaclass=_InstanceOf):
        @classmethod
        def now(cls, tz=None):
            return noon.astimezone(tz) if tz else cls(*noon.timetuple()[:6])

        @classmethod
        def today(cls):
            return cls(*noon.timetuple()[:6])

    for name, module in list(sys.modules.items()):
        if name == "app" or name.startswith("app."):
            if getattr(module, "date", None) is real_date:
                module.date = FrozenDate
            if getattr(module, "datetime", None) is real_datetime:
                module.datetime = FrozenDateTime
