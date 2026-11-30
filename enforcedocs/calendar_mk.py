"""Business-day arithmetic for North Macedonia, using the `holidays` package for public holidays.

The package supplies fixed holidays, Orthodox Easter and Ramazan Bajram, and moves a holiday that falls on a Sunday to the
following Monday (observed=True). Lunar (Islamic) dates are ESTIMATED by the package for future years and can be off by a day:
check them against the official list each year (tools/holiday_report.py lists them) and record corrections in
holiday_overrides.json ("add" / "remove"), which takes effect without waiting for a package release.
Kurban Bajram is not in the package's list, so it is not a non-working day here; confirm that matches the law.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import holidays as pyholidays

from . import config

OVERRIDES_FILE = Path(__file__).with_name("holiday_overrides.json")


def _overrides() -> tuple[frozenset[date], frozenset[date]]:
    data = json.loads(OVERRIDES_FILE.read_text(encoding="utf-8")) if OVERRIDES_FILE.exists() else {}
    return (frozenset(date.fromisoformat(d) for d in data.get("add", [])),
            frozenset(date.fromisoformat(d) for d in data.get("remove", [])))


def package_holidays(year: int) -> dict[date, str]:
    """Raw output of the package (date -> name), before overrides."""
    return dict(pyholidays.country_holidays("MK", years=year, observed=True))


@lru_cache(maxsize=None)
def holidays(year: int) -> frozenset[date]:
    """Non-working public holidays in North Macedonia for `year`: package list, minus/plus holiday_overrides.json."""
    add, remove = _overrides()
    return frozenset((set(package_holidays(year)) - remove) | {d for d in add if d.year == year})


def is_business_day(d: date, extra: frozenset[date] = frozenset()) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year) and d not in extra and d not in config.EXTRA_HOLIDAYS


def next_business_day(d: date, extra: frozenset[date] = frozenset()) -> date:
    while not is_business_day(d, extra):
        d += timedelta(days=1)
    return d


def deadline_after(start: date, days: int, extra: frozenset[date] = frozenset()) -> date:
    """Last allowed day: start + N calendar days, rolled forward to the next business day."""
    return next_business_day(start + timedelta(days=days), extra)
