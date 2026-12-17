from __future__ import annotations

import pytest

from timesheet_auditor.parsing import (
    format_hhmm,
    hours_from_minutes,
    minutes_from_time,
    parse_date,
    parse_time,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [("2026-03-02", "2026-03-02"), (" 2026-12-31 ", "2026-12-31")],
)
def test_parse_date_accepts_iso_dates(text, expected):
    assert parse_date(text).isoformat() == expected


@pytest.mark.parametrize(
    "text",
    ["02/03/2026", "2026-3-2", "2026-02-30", "2026-13-01", "", "yesterday", "2026-03-02T00:00"],
)
def test_parse_date_rejects_other_formats(text):
    assert parse_date(text) is None


@pytest.mark.parametrize(
    ("text", "hour", "minute"),
    [("09:00", 9, 0), ("9:05", 9, 5), ("00:00", 0, 0), ("23:59", 23, 59), (" 17:30 ", 17, 30)],
)
def test_parse_time_accepts_24h_times(text, hour, minute):
    parsed = parse_time(text)
    assert (parsed.hour, parsed.minute) == (hour, minute)


@pytest.mark.parametrize(
    "text",
    ["24:00", "25:99", "12:60", "9:5", "09:00:00", "9am", "0900", "", "09.00"],
)
def test_parse_time_rejects_invalid_values(text):
    assert parse_time(text) is None


def test_minutes_and_format_round_trip():
    assert minutes_from_time(parse_time("17:30")) == 1050
    assert format_hhmm(1050) == "17:30"
    assert format_hhmm(-5) == "00:00"
    assert format_hhmm(2000) == "24:00"


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(0, 0.0), (60, 1.0), (30, 0.5), (10, 0.17), (20, 0.33), (1, 0.02), (90, 1.5), (480, 8.0)],
)
def test_hours_from_minutes_rounds_half_up(minutes, expected):
    assert hours_from_minutes(minutes) == expected
