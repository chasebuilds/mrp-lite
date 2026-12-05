"""Settings TOML and the planning-bucket calendar."""

from __future__ import annotations

import bisect
import datetime as dt
import os
import tomllib
from pathlib import Path

from .model import Period, Settings

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


class ConfigError(ValueError):
    pass


def parse_date(v: object, what: str = "date") -> dt.date:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = str(v).strip()
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        raise ConfigError(f"{what}: expected YYYY-MM-DD, got {v!r}") from None


def settings_from_dict(data: dict) -> Settings:
    plan = data.get("planning", {})
    cal = data.get("calendar", {})
    if "start" not in plan:
        raise ConfigError("[planning] start = YYYY-MM-DD is required")
    bucket = str(plan.get("bucket", "week")).lower()
    if bucket in ("weekly", "weeks"):
        bucket = "week"
    if bucket in ("daily", "days"):
        bucket = "day"
    if bucket not in ("week", "day"):
        raise ConfigError(f"[planning] bucket must be 'week' or 'day', got {bucket!r}")
    horizon = int(plan.get("horizon", 12))
    if not 1 <= horizon <= 1000:
        raise ConfigError("[planning] horizon must be 1..1000 periods")
    decimals = int(plan.get("order_decimals", 0))
    if not 0 <= decimals <= 6:
        raise ConfigError("[planning] order_decimals must be 0..6")
    weekend = []
    for d in cal.get("weekend", ["sat", "sun"]):
        key = str(d).strip().lower()[:3]
        if key not in DAYS:
            raise ConfigError(f"[calendar] weekend: unknown day {d!r}")
        weekend.append(DAYS[key])
    if len(set(weekend)) >= 7:
        raise ConfigError("[calendar] weekend cannot cover every day")
    holidays = frozenset(parse_date(h, "[calendar] holidays") for h in cal.get("holidays", []))
    tol = int(plan.get("reschedule_tolerance", 0))
    return Settings(
        start=parse_date(plan["start"], "[planning] start"),
        bucket=bucket,
        horizon=horizon,
        order_decimals=decimals,
        weekend=tuple(sorted(set(weekend))),
        holidays=holidays,
        reschedule_tolerance=max(0, tol),
    )


def load_settings(path: str | os.PathLike) -> Settings:
    p = Path(path)
    try:
        with p.open("rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"settings file not found: {p}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{p.name}: {exc}") from None
    return settings_from_dict(data)


def is_working(s: Settings, day: dt.date) -> bool:
    return day.weekday() not in s.weekend and day not in s.holidays


def build_periods(s: Settings) -> list[Period]:
    """Weekly buckets are 7 calendar days from ``start``; a week with no working days is a closed period.
    Daily buckets are working days only, so non-working days never appear as periods."""
    out: list[Period] = []
    if s.bucket == "week":
        for i in range(s.horizon):
            a = s.start + dt.timedelta(days=7 * i)
            b = a + dt.timedelta(days=6)
            wd = sum(is_working(s, a + dt.timedelta(days=k)) for k in range(7))
            out.append(Period(i + 1, a, b, wd))
        return out
    day = s.start
    while len(out) < s.horizon:
        if is_working(s, day):
            out.append(Period(len(out) + 1, day, day, 1))
        day += dt.timedelta(days=1)
    return out


def period_of(periods: list[Period], day: dt.date) -> int:
    """Map a date to a period index: 0 = before the horizon (past due), len+1 = after it.
    A non-working day in daily buckets maps to the previous working day (needed earlier, never later)."""
    if not periods or day < periods[0].start:
        return 0
    if day > periods[-1].end:
        return len(periods) + 1
    starts = [p.start for p in periods]
    return bisect.bisect_right(starts, day)


def periods_per_year(s: Settings) -> int:
    if s.bucket == "week":
        return 52
    return 52 * (7 - len(s.weekend))
