"""Strict, small parsing and formatting helpers shared across the package.

Everything in the audit works in whole minutes; hours are only produced for
display and reporting (rounded half-up to two decimals).
"""

from __future__ import annotations

import re
from datetime import date, time
from decimal import ROUND_HALF_UP, Decimal

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_date(value: str) -> date | None:
    """Return a date for a strict ``YYYY-MM-DD`` string, else ``None``."""
    text = value.strip()
    if not DATE_PATTERN.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_time(value: str) -> time | None:
    """Return a time for a strict 24h ``HH:MM`` string, else ``None``.

    ``H:MM`` is tolerated; seconds, AM/PM markers and out-of-range values are
    rejected so that sloppy source data surfaces as an anomaly.
    """
    match = TIME_PATTERN.match(value.strip())
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def minutes_from_time(value: time) -> int:
    """Minutes elapsed since midnight."""
    return value.hour * 60 + value.minute


def format_hhmm(minutes: int) -> str:
    """Format minutes since midnight as ``HH:MM`` (clamped to one day)."""
    minutes = max(0, min(minutes, 24 * 60))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def hours_from_minutes(minutes: int) -> float:
    """Convert minutes to hours, rounded half-up to two decimals."""
    value = (Decimal(minutes) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(value)


def percent_from_minutes(part: int, whole: int) -> float:
    """Return ``part / whole`` as a fraction rounded to four decimals (0.0 if empty)."""
    if whole <= 0:
        return 0.0
    value = (Decimal(part) / Decimal(whole)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return float(value)
