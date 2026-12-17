"""The audit rules engine.

Pipeline
--------
1. Evaluate every source row on its own (parsing, blocking anomalies).
2. Flag duplicate rows; the first occurrence is kept.
3. Per employee and day: subtract overlaps (credited once, chronologically),
   deduct breaks, count night minutes, allocate daily overtime from the end of
   the day backwards.
4. Per employee and ISO week: allocate weekly overtime from the end of the week
   backwards, excluding minutes already paid as daily overtime.
5. Aggregate per employee and overall.

All arithmetic is in whole minutes, so totals are exact and add up.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time

from .config import Config
from .models import (
    Anomaly,
    AuditResult,
    EmployeeSummary,
    RawRow,
    Shift,
    ShiftResult,
    Totals,
)
from .parsing import hours_from_minutes, minutes_from_time, parse_date, parse_time

#: rule id -> (name, severity)
RULES: dict[str, tuple[str, str]] = {
    "E001": ("INVALID_DATE", "high"),
    "E002": ("INVALID_TIME", "high"),
    "E003": ("MISSING_CLOCK_IN", "high"),
    "E004": ("MISSING_CLOCK_OUT", "high"),
    "E005": ("CLOCK_OUT_NOT_AFTER_CLOCK_IN", "high"),
    "E006": ("SHIFT_EXCEEDS_MAX_HOURS", "high"),
    "E007": ("DUPLICATE_ROW", "medium"),
    "E008": ("OVERLAPPING_SHIFT", "high"),
    "E009": ("WEEKEND_WORK", "low"),
    "E010": ("INVALID_BREAK_MINUTES", "medium"),
    "E011": ("BREAK_EXCEEDS_SHIFT", "medium"),
    "E012": ("MISSING_EMPLOYEE_ID", "high"),
}

SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}
SEVERITY_ORDER = ("high", "medium", "low")


# --------------------------------------------------------------------------- #
# interval helpers (minutes since midnight)
# --------------------------------------------------------------------------- #
def _interval_minutes(intervals: Iterable[tuple[int, int]]) -> int:
    return sum(end - start for start, end in intervals)


def _merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping or touching half-open intervals."""
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _subtract(interval: tuple[int, int], covered: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return the parts of ``interval`` not covered by merged ``covered`` intervals."""
    start, end = interval
    parts: list[tuple[int, int]] = []
    cursor = start
    for cov_start, cov_end in covered:
        if cov_end <= cursor:
            continue
        if cov_start >= end:
            break
        if cov_start > cursor:
            parts.append((cursor, min(cov_start, end)))
        cursor = max(cursor, cov_end)
        if cursor >= end:
            break
    if cursor < end:
        parts.append((cursor, end))
    return [(a, b) for a, b in parts if b > a]


def _deduct_break(segments: list[tuple[int, int]], break_minutes: int) -> list[tuple[int, int]]:
    """Remove unpaid break minutes from the end of the shift's paid time."""
    if break_minutes <= 0 or not segments:
        return list(segments)
    remaining = break_minutes
    kept: list[tuple[int, int]] = []
    for start, end in reversed(segments):
        if remaining <= 0:
            kept.append((start, end))
            continue
        length = end - start
        take = min(remaining, length)
        remaining -= take
        if length - take > 0:
            kept.append((start, end - take))
    kept.reverse()
    return kept


def _night_windows(config: Config) -> list[tuple[int, int]]:
    """Night periods as half-open minute ranges within a single day."""
    start = minutes_from_time(config.night_start)
    end = minutes_from_time(config.night_end)
    if start == end:
        return []
    if start < end:
        return [(start, end)]
    return [(0, end), (start, 24 * 60)]


def _overlap_minutes(
    segments: list[tuple[int, int]], windows: list[tuple[int, int]]
) -> int:
    total = 0
    for seg_start, seg_end in segments:
        for win_start, win_end in windows:
            low = max(seg_start, win_start)
            high = min(seg_end, win_end)
            if high > low:
                total += high - low
    return total


# --------------------------------------------------------------------------- #
# row evaluation
# --------------------------------------------------------------------------- #
def _anomaly(rule_id: str, raw: RawRow, message: str) -> Anomaly:
    name, severity = RULES[rule_id]
    return Anomaly(
        rule_id=rule_id,
        rule_name=name,
        severity=severity,
        row_number=raw.row_number,
        employee_id=raw.employee_id.strip(),
        employee_name=raw.employee_name.strip(),
        date=raw.date.strip(),
        message=message,
    )


def _parse_break_minutes(text: str) -> int | None:
    value = text.strip()
    if value == "":
        return 0
    try:
        number = float(value)
    except ValueError:
        return None
    if number < 0 or not number.is_integer():
        return None
    return int(number)


def _evaluate_row(raw: RawRow, config: Config) -> ShiftResult:
    shift = Shift(
        row_number=raw.row_number,
        employee_id=raw.employee_id.strip(),
        employee_name=raw.employee_name.strip(),
        date=None,
        clock_in=None,
        clock_out=None,
        break_minutes=0,
        raw=raw,
    )
    result = ShiftResult(shift=shift)

    if not shift.employee_id:
        result.anomalies.append(
            _anomaly("E012", raw, "employee_id is empty; the row cannot be attributed")
        )

    parsed_date = parse_date(raw.date)
    if parsed_date is None:
        result.anomalies.append(
            _anomaly("E001", raw, f"date {raw.date.strip()!r} is not a valid YYYY-MM-DD date")
        )

    in_text = raw.clock_in.strip()
    out_text = raw.clock_out.strip()
    clock_in: time | None = None
    clock_out: time | None = None

    if in_text == "":
        result.anomalies.append(_anomaly("E003", raw, "clock_in is missing"))
    else:
        clock_in = parse_time(in_text)
        if clock_in is None:
            result.anomalies.append(
                _anomaly("E002", raw, f"clock_in {in_text!r} is not a valid HH:MM time")
            )

    if out_text == "":
        result.anomalies.append(_anomaly("E004", raw, "clock_out is missing"))
    else:
        clock_out = parse_time(out_text)
        if clock_out is None:
            result.anomalies.append(
                _anomaly("E002", raw, f"clock_out {out_text!r} is not a valid HH:MM time")
            )

    break_minutes = _parse_break_minutes(raw.break_minutes)
    if break_minutes is None:
        result.anomalies.append(
            _anomaly(
                "E010",
                raw,
                f"break_minutes {raw.break_minutes.strip()!r} is not a non-negative whole "
                "number; treated as 0",
            )
        )
        break_minutes = 0

    shift.date = parsed_date
    shift.clock_in = clock_in
    shift.clock_out = clock_out
    shift.break_minutes = break_minutes

    if (
        parsed_date is None
        or clock_in is None
        or clock_out is None
        or not shift.employee_id
    ):
        return result  # blocking anomaly: row is excluded from all totals

    start = minutes_from_time(clock_in)
    end = minutes_from_time(clock_out)
    if end <= start:
        result.anomalies.append(
            _anomaly(
                "E005",
                raw,
                f"clock_out ({out_text}) is not after clock_in ({in_text}); "
                "overnight shifts must be split into two rows",
            )
        )
        return result

    duration = end - start
    result.duration_minutes = duration
    result.net_minutes = max(0, duration - break_minutes)
    if break_minutes >= duration:
        result.anomalies.append(
            _anomaly(
                "E011",
                raw,
                f"break_minutes ({break_minutes}) leave no paid time in a "
                f"{duration} minute shift; net hours clamped to 0",
            )
        )
    if duration > config.max_shift_minutes:
        result.anomalies.append(
            _anomaly(
                "E006",
                raw,
                f"shift lasts {hours_from_minutes(duration):.2f} h, above the "
                f"{config.max_shift_hours:g} h limit",
            )
        )
    result.counted = True
    result.weekend = parsed_date.weekday() in config.weekend_days
    iso = parsed_date.isocalendar()
    result.week_key = (iso[0], iso[1])
    return result


def _norm_time_text(text: str) -> str:
    parsed = parse_time(text)
    return f"{parsed.hour:02d}:{parsed.minute:02d}" if parsed else text.strip()


def _norm_break_text(text: str) -> str:
    parsed = _parse_break_minutes(text)
    return str(parsed) if parsed is not None else text.strip()


def _flag_duplicates(results: list[ShiftResult]) -> None:
    seen: dict[tuple[str, str, str, str, str], int] = {}
    for result in results:
        raw = result.shift.raw
        key = (
            raw.employee_id.strip().lower(),
            raw.date.strip(),
            _norm_time_text(raw.clock_in),
            _norm_time_text(raw.clock_out),
            _norm_break_text(raw.break_minutes),
        )
        if key in seen:
            result.counted = False
            result.anomalies.append(
                _anomaly(
                    "E007",
                    raw,
                    f"identical to row {seen[key]}; duplicate rows are excluded from totals",
                )
            )
        else:
            seen[key] = raw.row_number


# --------------------------------------------------------------------------- #
# time rules
# --------------------------------------------------------------------------- #
def _apply_time_rules(results: list[ShiftResult], config: Config) -> None:
    windows = _night_windows(config)
    counted = [r for r in results if r.counted]

    by_day: dict[tuple[str, date], list[ShiftResult]] = defaultdict(list)
    for result in counted:
        shift = result.shift
        assert shift.date is not None
        by_day[(shift.employee_id, shift.date)].append(result)

    day_totals: dict[tuple[str, date], int] = {}
    for key, items in by_day.items():
        employee_id, day = key
        items.sort(key=lambda r: (r.shift.clock_in, r.shift.clock_out, r.shift.row_number))
        covered: list[tuple[int, int]] = []
        for result in items:
            shift = result.shift
            assert shift.clock_in is not None and shift.clock_out is not None
            start = minutes_from_time(shift.clock_in)
            end = minutes_from_time(shift.clock_out)
            fresh = _subtract((start, end), covered)
            credited = _interval_minutes(fresh)
            if credited < end - start:
                overlap = (end - start) - credited
                result.anomalies.append(
                    _anomaly(
                        "E008",
                        shift.raw,
                        f"overlaps an earlier shift for {employee_id} on {day.isoformat()} by "
                        f"{hours_from_minutes(overlap):.2f} h; overlapping time is counted once",
                    )
                )
            covered = _merge(covered + fresh)
            paid = _deduct_break(fresh, shift.break_minutes)
            result.paid_segments = paid
            result.counted_minutes = _interval_minutes(paid)
            result.night_minutes = _overlap_minutes(paid, windows)
            day_totals[key] = day_totals.get(key, 0) + result.counted_minutes

        # Daily overtime: the minutes beyond the daily threshold, taken from the
        # end of the day backwards (the last hours worked are the overtime hours).
        remaining = max(0, day_totals[key] - config.daily_overtime_minutes)
        for result in reversed(items):
            if remaining <= 0:
                break
            take = min(remaining, result.counted_minutes)
            result.daily_ot_minutes = take
            remaining -= take

    # Weekly overtime, per employee and ISO week.
    by_week: dict[tuple[str, int, int], list[date]] = defaultdict(list)
    for employee_id, day in by_day:
        iso = day.isocalendar()
        by_week[(employee_id, iso[0], iso[1])].append(day)

    for (employee_id, _year, _week), days in by_week.items():
        week_total = sum(day_totals[(employee_id, day)] for day in days)
        excess = max(0, week_total - config.weekly_overtime_minutes)
        daily_ot_total = sum(
            r.daily_ot_minutes for day in days for r in by_day[(employee_id, day)]
        )
        remaining = max(0, excess - daily_ot_total)
        for day in sorted(days, reverse=True):
            if remaining <= 0:
                break
            for result in reversed(by_day[(employee_id, day)]):
                if remaining <= 0:
                    break
                available = result.counted_minutes - result.daily_ot_minutes
                take = min(remaining, available)
                result.weekly_ot_minutes = take
                remaining -= take

    for result in counted:
        result.regular_minutes = (
            result.counted_minutes - result.daily_ot_minutes - result.weekly_ot_minutes
        )


# --------------------------------------------------------------------------- #
# aggregation
# --------------------------------------------------------------------------- #
def _summarise_employees(results: list[ShiftResult]) -> list[EmployeeSummary]:
    grouped: dict[str, list[ShiftResult]] = defaultdict(list)
    for result in results:
        grouped[result.shift.employee_id].append(result)

    summaries: list[EmployeeSummary] = []
    for employee_id in sorted(grouped):
        items = grouped[employee_id]
        counted = [r for r in items if r.counted]
        names = Counter(
            r.shift.employee_name for r in items if r.shift.employee_name
        )
        name = sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if names else "(unnamed)"
        anomalies = [a for r in items for a in r.anomalies]
        summaries.append(
            EmployeeSummary(
                employee_id=employee_id or "(missing)",
                employee_name=name,
                days_worked=len({r.shift.date for r in counted}),
                shifts=len(counted),
                net_minutes=sum(r.counted_minutes for r in counted),
                regular_minutes=sum(r.regular_minutes for r in counted),
                daily_ot_minutes=sum(r.daily_ot_minutes for r in counted),
                weekly_ot_minutes=sum(r.weekly_ot_minutes for r in counted),
                night_minutes=sum(r.night_minutes for r in counted),
                weekend_minutes=sum(r.counted_minutes for r in counted if r.weekend),
                anomalies=len(anomalies),
                high_severity_anomalies=sum(1 for a in anomalies if a.severity == "high"),
            )
        )
    return summaries


def audit_rows(
    rows: list[RawRow],
    config: Config | None = None,
    *,
    source: str = "<memory>",
    generated_at: datetime | None = None,
) -> AuditResult:
    """Audit raw timesheet rows against ``config`` and aggregate the results."""
    config = config or Config()
    generated_at = generated_at or datetime.now(UTC).replace(microsecond=0)

    results = [_evaluate_row(raw, config) for raw in rows]
    _flag_duplicates(results)

    for result in results:
        if result.counted and result.weekend:
            assert result.shift.date is not None
            result.anomalies.append(
                _anomaly(
                    "E009",
                    result.shift.raw,
                    f"work on {result.shift.date.strftime('%A')}, a configured weekend day",
                )
            )

    _apply_time_rules(results, config)

    anomalies = sorted(
        (a for r in results for a in r.anomalies),
        key=lambda a: (SEVERITY_RANK.get(a.severity, 9), a.row_number or 0, a.rule_id),
    )
    employees = _summarise_employees(results)

    totals = Totals(
        net_minutes=sum(e.net_minutes for e in employees),
        regular_minutes=sum(e.regular_minutes for e in employees),
        daily_ot_minutes=sum(e.daily_ot_minutes for e in employees),
        weekly_ot_minutes=sum(e.weekly_ot_minutes for e in employees),
        night_minutes=sum(e.night_minutes for e in employees),
        weekend_minutes=sum(e.weekend_minutes for e in employees),
    )

    counted_dates = [r.shift.date for r in results if r.counted and r.shift.date is not None]
    if not counted_dates:
        counted_dates = [r.shift.date for r in results if r.shift.date is not None]

    return AuditResult(
        source=source,
        generated_at=generated_at,
        config=config,
        results=results,
        anomalies=anomalies,
        employees=employees,
        totals=totals,
        rows_read=len(rows),
        period_start=min(counted_dates) if counted_dates else None,
        period_end=max(counted_dates) if counted_dates else None,
    )
