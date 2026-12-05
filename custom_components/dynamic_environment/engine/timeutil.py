"""Time helpers: HH:MM parsing, windows across midnight, weekend detection."""

from __future__ import annotations

from datetime import date, datetime, timedelta


def parse_hhmm(value: str) -> int:
    """``"22:30"`` → minutes after midnight. Raises ValueError on bad input."""
    hour_text, _, minute_text = value.partition(":")
    hour, minute = int(hour_text), int(minute_text)
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError(f"invalid HH:MM: {value!r}")
    return hour * 60 + minute


def minutes_of(moment: datetime) -> int:
    """Minutes after midnight of *moment* (naive or aware)."""
    return moment.hour * 60 + moment.minute


def in_window(minutes: int, start: str, end: str) -> bool:
    """True if *minutes* lies within [start, end), wrapping at midnight.

    ``start == end`` means "all day".
    """
    start_m, end_m = parse_hhmm(start), parse_hhmm(end)
    if start_m == end_m:
        return True
    if start_m < end_m:
        return start_m <= minutes < end_m
    return minutes >= start_m or minutes < end_m


def is_weekend(day: date) -> bool:
    """Saturday/Sunday (DE convention; holidays are out of scope in v1)."""
    return day.weekday() >= 5


def wake_band(wake_times, day: date) -> tuple[int, int] | None:
    """The person's wake band (from, to) in minutes for *day* (D-2026-90).

    Each entry names weekdays (0 = Monday … 6 = Sunday) and an
    HH:MM from-to span; the **first** entry covering *day* wins, so the
    editor's order decides. ``None`` says the day carries no schedule —
    then only alarms and bed sensors speak for this sleeper's morning.
    """
    wanted = day.weekday()
    for entry in wake_times:
        if wanted in entry.days:
            return parse_hhmm(entry.start), parse_hhmm(entry.end)
    return None


def minutes_until(target_minutes: int, now: datetime) -> float:
    """Minutes from *now* until the next occurrence of *target_minutes*."""
    current = minutes_of(now) + now.second / 60
    delta = target_minutes - current
    if delta <= 0:
        delta += 24 * 60
    return delta


def as_minutes(value: object) -> float | None:
    """Coerce timedelta/datetime.time/HH:MM strings to minutes, else None."""
    if isinstance(value, timedelta):
        return value.total_seconds() / 60
    if isinstance(value, str):
        try:
            return float(parse_hhmm(value))
        except ValueError:
            return None
    return None
