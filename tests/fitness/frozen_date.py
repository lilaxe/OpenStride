"""Fixed "today" for the scenarios run in a subprocess (tests/fitness/_scenario.py, tests/api/_scenario.py).

The application reads the clock through `date.today()` and `datetime.now()`; a scenario whose results depend on
the real day (week boundaries, days to a race) would change from one day to the next. A scenario calls
`freeze_app_clock()` before any computation: it loads the computation packages (a module imported later would keep
the real clock), then, when OPENSTRIDE_FROZEN_DATE is set (by `run_scenario`), the
names `date` and `datetime` of the application modules are replaced by subclasses whose `today()` / `now()`
return that day (noon). The `datetime` module itself is untouched, so pydantic and SQLAlchemy keep the real types.
"""

import datetime as _dt
import importlib
import os
import pkgutil
import sys

FIXED_TODAY = _dt.date(2026, 12, 2)  # a Wednesday: the week is neither starting nor ending
ENV_VAR = "OPENSTRIDE_FROZEN_DATE"
_clock: dict = {}  # "day": the frozen day, moved by move_clock()
PACKAGES = ("app.fitness", "app.goals", "app.season", "app.plan")  # loaded before the freeze


class _InstanceOf(type):
    """The frozen classes still accept real date / datetime objects (isinstance checks of the application)."""

    def __instancecheck__(cls, obj):
        return isinstance(obj, cls.__mro__[1])


def _load_packages() -> None:
    for name in PACKAGES:
        package = importlib.import_module(name)
        for module in pkgutil.walk_packages(package.__path__, f"{name}."):
            importlib.import_module(module.name)


def move_clock(day: _dt.date) -> None:
    """The frozen application lives on `day` from now on (scenarios over several weeks, tests/flows)."""
    _clock["day"] = day


def freeze_app_clock() -> None:
    """Freeze `date.today()` and `datetime.now()` as seen by the `app` modules (if the variable is set)."""
    frozen = os.environ.get(ENV_VAR)
    if not frozen:
        return
    _load_packages()
    real_date, real_datetime = _dt.date, _dt.datetime
    move_clock(real_date.fromisoformat(frozen))

    def noon():
        return real_datetime.combine(_clock["day"], _dt.time(12, 0))

    class FrozenDate(real_date, metaclass=_InstanceOf):
        @classmethod
        def today(cls):
            return cls(*_clock["day"].timetuple()[:3])

    class FrozenDateTime(real_datetime, metaclass=_InstanceOf):
        @classmethod
        def now(cls, tz=None):
            return noon().astimezone(tz) if tz else cls(*noon().timetuple()[:6])

        @classmethod
        def today(cls):
            return cls(*noon().timetuple()[:6])

    for name, module in list(sys.modules.items()):
        if name == "app" or name.startswith("app."):
            if getattr(module, "date", None) is real_date:
                module.date = FrozenDate
            if getattr(module, "datetime", None) is real_datetime:
                module.datetime = FrozenDateTime
