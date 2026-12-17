"""Hour math, overtime allocation and every anomaly rule."""

from __future__ import annotations

from datetime import time

import pytest

from timesheet_auditor.config import Config
from timesheet_auditor.demo import demo_rows
from timesheet_auditor.loader import load_timesheet
from timesheet_auditor.parsing import hours_from_minutes
from timesheet_auditor.rules import audit_rows

from .conftest import make_row

MON = "2026-03-02"
TUE = "2026-03-03"
WED = "2026-03-04"
THU = "2026-03-05"
FRI = "2026-03-06"
SAT = "2026-03-07"
SUN = "2026-03-08"
NEXT_MON = "2026-03-09"
NEXT_TUE = "2026-03-10"
NEXT_WED = "2026-03-11"
NEXT_THU = "2026-03-12"
NEXT_FRI = "2026-03-13"


def rule_ids(result) -> list[str]:
    return [a.rule_id for a in result.anomalies]


def only(result):
    return result.results[0]


def hrs(minutes: int) -> float:
    return hours_from_minutes(minutes)


# --------------------------------------------------------------------------- #
# net hours, breaks, daily overtime
# --------------------------------------------------------------------------- #
def test_net_hours_is_duration_minus_break(audit):
    result = audit([(MON, "09:00", "17:30", "30")])
    row = only(result)
    assert hrs(row.duration_minutes) == 8.5
    assert hrs(row.net_minutes) == 8.0
    assert hrs(row.counted_minutes) == 8.0
    assert row.anomalies == []
    assert result.totals.daily_ot_minutes == 0


def test_break_defaults_to_zero_and_empty_break_is_zero(audit):
    result = audit([(MON, "09:00", "17:00", ""), (TUE, "09:00", "17:00")])
    assert [hrs(r.net_minutes) for r in result.results] == [8.0, 8.0]


def test_break_with_decimal_notation_is_accepted(audit):
    result = audit([(MON, "09:00", "17:30", "30.0")])
    assert hrs(only(result).net_minutes) == 8.0
    assert result.anomalies == []


def test_exactly_eight_hours_is_not_overtime(audit):
    result = audit([(MON, "09:00", "17:00")])
    assert result.totals.daily_ot_minutes == 0
    assert result.totals.weekly_ot_minutes == 0


def test_daily_overtime_above_eight_hours(audit):
    result = audit([(MON, "08:00", "18:30", "30")])  # 10.0 net hours
    row = only(result)
    assert hrs(row.counted_minutes) == 10.0
    assert hrs(row.daily_ot_minutes) == 2.0
    assert hrs(row.regular_minutes) == 8.0
    assert row.weekly_ot_minutes == 0
    assert result.totals.daily_ot_minutes == 120


def test_one_minute_over_eight_hours_counts_as_overtime(audit):
    result = audit([(MON, "09:00", "17:01")])
    assert result.totals.daily_ot_minutes == 1


def test_multiple_shifts_in_a_day_share_the_daily_threshold(audit):
    result = audit(
        [
            (MON, "08:00", "12:00", "0"),  # 4 h
            (MON, "13:00", "18:00", "0"),  # 5 h
        ]
    )
    first, second = result.results
    assert hrs(first.counted_minutes) == 4.0
    assert hrs(second.counted_minutes) == 5.0
    # 9 h day -> 1 h overtime, taken from the end of the day (the second shift)
    assert first.daily_ot_minutes == 0
    assert hrs(second.daily_ot_minutes) == 1.0
    assert hrs(first.regular_minutes) == 4.0
    assert hrs(second.regular_minutes) == 4.0
    assert hrs(result.employees[0].net_minutes) == 9.0


def test_daily_overtime_spans_both_shifts_when_needed(audit):
    result = audit(
        [
            (MON, "06:00", "15:00", "0"),  # 9 h
            (MON, "16:00", "21:00", "0"),  # 5 h  -> 14 h day, 6 h overtime
        ]
    )
    first, second = result.results
    assert hrs(second.daily_ot_minutes) == 5.0
    assert hrs(first.daily_ot_minutes) == 1.0
    assert hrs(first.regular_minutes) == 8.0
    assert hrs(second.regular_minutes) == 0.0


# --------------------------------------------------------------------------- #
# weekly overtime
# --------------------------------------------------------------------------- #
def test_six_eight_hour_days_produce_weekly_overtime(audit):
    result = audit([(day, "08:00", "16:30", "30") for day in (MON, TUE, WED, THU, FRI, SAT)])
    assert hrs(result.totals.net_minutes) == 48.0
    assert result.totals.daily_ot_minutes == 0
    assert hrs(result.totals.weekly_ot_minutes) == 8.0
    # Weekly overtime is allocated to the last day worked.
    assert hrs(result.results[-1].weekly_ot_minutes) == 8.0
    assert all(r.weekly_ot_minutes == 0 for r in result.results[:-1])


def test_weekly_overtime_does_not_double_count_daily_overtime(audit):
    # 42 h week: one 10 h day (2 h daily OT) and four 8 h days -> weekly excess 2 h,
    # already paid as daily overtime, so weekly OT is 0.
    result = audit(
        [
            (MON, "08:00", "18:30", "30"),
            (TUE, "09:00", "17:30", "30"),
            (WED, "09:00", "17:30", "30"),
            (THU, "09:00", "17:30", "30"),
            (FRI, "09:00", "17:30", "30"),
        ]
    )
    assert hrs(result.totals.net_minutes) == 42.0
    assert hrs(result.totals.daily_ot_minutes) == 2.0
    assert result.totals.weekly_ot_minutes == 0


def test_weekly_overtime_starts_after_daily_overtime_is_exhausted(audit):
    # 58 h week: six 8 h days + one 10 h day -> daily OT 2 h, weekly excess 18 h,
    # weekly OT 16 h. Total OT 18 h = 58 - 40.
    result = audit(
        [
            (MON, "08:00", "18:30", "30"),
            (TUE, "09:00", "17:30", "30"),
            (WED, "09:00", "17:30", "30"),
            (THU, "09:00", "17:30", "30"),
            (FRI, "09:00", "17:30", "30"),
            (SAT, "09:00", "17:30", "30"),
            (SUN, "09:00", "17:30", "30"),
        ]
    )
    assert hrs(result.totals.net_minutes) == 58.0
    assert hrs(result.totals.daily_ot_minutes) == 2.0
    assert hrs(result.totals.weekly_ot_minutes) == 16.0
    assert hrs(result.totals.total_ot_minutes) == 18.0
    # 16 h of weekly overtime: 8 h Sunday + 8 h Saturday
    by_day = {r.shift.date.isoformat(): r for r in result.results}
    assert hrs(by_day[SUN].weekly_ot_minutes) == 8.0
    assert hrs(by_day[SAT].weekly_ot_minutes) == 8.0
    assert hrs(by_day[FRI].weekly_ot_minutes) == 0.0


def test_weekly_overtime_allocates_partial_last_day(audit):
    # 45 h week: five 8 h days + 5 h Saturday -> 5 h weekly overtime on Saturday.
    result = audit(
        [(day, "09:00", "17:30", "30") for day in (MON, TUE, WED, THU, FRI)]
        + [(SAT, "09:00", "14:00", "0")]
    )
    assert hrs(result.totals.net_minutes) == 45.0
    assert hrs(result.results[-1].weekly_ot_minutes) == 5.0
    assert hrs(result.results[-1].regular_minutes) == 0.0


def test_weeks_are_iso_weeks_so_sunday_and_monday_are_separate(audit):
    result = audit(
        [
            (day, "09:00", "17:30", "30")
            for day in (MON, TUE, WED, THU, FRI, SAT, SUN, NEXT_MON, NEXT_TUE, NEXT_WED)
        ]
    )
    assert result.results[0].week_key == (2026, 10)
    assert result.results[6].week_key == (2026, 10)  # Sunday closes week 10
    assert result.results[7].week_key == (2026, 11)
    # 56 h in week 10 -> 16 h weekly overtime (Saturday + Sunday are the last 16 h);
    # week 11 has only 24 h and must not inherit any overtime.
    assert hrs(result.totals.weekly_ot_minutes) == 16.0
    assert hrs(result.results[6].weekly_ot_minutes) == 8.0
    assert hrs(result.results[5].weekly_ot_minutes) == 8.0
    assert all(r.weekly_ot_minutes == 0 for r in result.results[7:])


def test_weekly_overtime_is_per_employee(audit):
    result = audit(
        [
            (day, "09:00", "17:30", "30", "E-1", "One")
            for day in (MON, TUE, WED, THU, FRI, SAT)
        ]
        + [
            (day, "09:00", "17:30", "30", "E-2", "Two")
            for day in (MON, TUE, WED, THU, FRI)
        ]
    )
    assert hrs(result.totals.weekly_ot_minutes) == 8.0
    by_emp = {e.employee_id: e for e in result.employees}
    assert hrs(by_emp["E-1"].weekly_ot_minutes) == 8.0
    assert by_emp["E-2"].weekly_ot_minutes == 0


# --------------------------------------------------------------------------- #
# night hours
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("clock_in", "clock_out", "expected_minutes"),
    [
        ("22:00", "23:00", 60),  # fully inside 22:00-06:00
        ("21:00", "23:00", 60),  # only the part after 22:00
        ("00:00", "06:00", 360),  # early morning, ends at the window edge
        ("00:00", "08:00", 360),
        ("05:00", "07:00", 60),
        ("06:00", "07:00", 0),  # window ends at 06:00
        ("09:00", "22:00", 0),  # ends exactly when night starts
        ("09:00", "17:30", 0),
    ],
)
def test_night_hours_overlap_with_22_to_06(audit, clock_in, clock_out, expected_minutes):
    result = audit([(MON, clock_in, clock_out, "0")])
    assert only(result).night_minutes == expected_minutes
    assert result.totals.night_minutes == expected_minutes


def test_break_is_deducted_from_the_end_and_reduces_night_hours(audit):
    # 20:00-23:30 with a 30 min break -> paid until 23:00 -> 1 h night
    result = audit([(MON, "20:00", "23:30", "30")])
    row = only(result)
    assert hrs(row.counted_minutes) == 3.0
    assert hrs(row.night_minutes) == 1.0


def test_night_window_is_configurable(audit):
    config = Config(night_start=time(21, 0), night_end=time(5, 0))
    result = audit([(MON, "20:00", "23:00", "0"), (TUE, "05:00", "07:00", "0")], config=config)
    assert hrs(result.results[0].night_minutes) == 2.0  # 21:00-23:00
    assert result.results[1].night_minutes == 0  # starts at 05:00, window ends 05:00


def test_night_window_wrapping_past_midnight_is_handled(audit):
    config = Config(night_start=time(20, 0), night_end=time(4, 0))
    result = audit([(MON, "02:00", "06:00", "0"), (TUE, "19:00", "23:00", "0")], config=config)
    assert hrs(result.results[0].night_minutes) == 2.0  # 02:00-04:00
    assert hrs(result.results[1].night_minutes) == 3.0  # 20:00-23:00


# --------------------------------------------------------------------------- #
# weekend detection
# --------------------------------------------------------------------------- #
def test_weekend_flag_and_low_severity_anomaly(audit):
    result = audit([(FRI, "09:00", "17:00"), (SAT, "09:00", "17:00"), (SUN, "09:00", "17:00")])
    friday, saturday, sunday = result.results
    assert friday.weekend is False
    assert saturday.weekend is True
    assert sunday.weekend is True
    assert [a.rule_id for a in saturday.anomalies] == ["E009"]
    assert saturday.anomalies[0].severity == "low"
    assert result.totals.weekend_minutes == 960
    assert result.anomalies[0].rule_name == "WEEKEND_WORK"


def test_weekend_days_are_configurable(audit):
    config = Config(weekend_days=frozenset({4}))  # Friday only
    result = audit([(FRI, "09:00", "17:00"), (SAT, "09:00", "17:00")], config=config)
    assert result.results[0].weekend is True
    assert result.results[1].weekend is False
    assert [a.rule_id for a in result.anomalies] == ["E009"]
    assert result.anomalies[0].employee_id == "E-1"
    assert "Friday" in result.anomalies[0].message


def test_empty_weekend_days_disables_weekend_flag(audit):
    config = Config(weekend_days=frozenset())
    result = audit([(SAT, "09:00", "17:00")], config=config)
    assert result.results[0].weekend is False
    assert result.anomalies == []


# --------------------------------------------------------------------------- #
# anomaly rules: blocking (excluded from totals)
# --------------------------------------------------------------------------- #
def test_invalid_date_is_excluded(audit):
    result = audit([("2026-02-30", "09:00", "17:00"), ("02/03/2026", "09:00", "17:00")])
    assert rule_ids(result) == ["E001", "E001"]
    assert all(not r.counted for r in result.results)
    assert result.totals.net_minutes == 0
    assert result.shifts_excluded == 2
    assert result.anomalies[0].severity == "high"


def test_missing_clock_in_is_excluded(audit):
    result = audit([(MON, "", "17:00")])
    assert rule_ids(result) == ["E003"]
    assert not only(result).counted
    assert result.totals.net_minutes == 0


def test_missing_clock_out_is_excluded(audit):
    result = audit([(MON, "09:00", "")])
    assert rule_ids(result) == ["E004"]
    assert not only(result).counted
    assert only(result).duration_minutes == 0


def test_both_clock_times_missing_reports_both_rules(audit):
    result = audit([(MON, "", "")])
    assert sorted(rule_ids(result)) == ["E003", "E004"]
    assert not only(result).counted


def test_invalid_time_is_excluded(audit):
    result = audit([(MON, "25:00", "17:00"), (TUE, "09:00", "9am"), (WED, "09:00:00", "17:00")])
    assert rule_ids(result) == ["E002", "E002", "E002"]
    assert all(not r.counted for r in result.results)
    assert result.totals.net_minutes == 0


def test_clock_out_equal_to_clock_in_is_excluded(audit):
    result = audit([(MON, "09:00", "09:00")])
    assert rule_ids(result) == ["E005"]
    assert not only(result).counted


def test_clock_out_before_clock_in_is_excluded(audit):
    # An overnight shift must be split into two rows; it is flagged, not guessed.
    result = audit([(MON, "22:00", "06:00", "30")])
    assert rule_ids(result) == ["E005"]
    assert not only(result).counted
    assert "overnight" in result.anomalies[0].message.lower()
    assert result.totals.net_minutes == 0


def test_missing_employee_id_is_excluded(audit):
    result = audit([(MON, "09:00", "17:00", "0", "", "No Id")])
    assert rule_ids(result) == ["E012"]
    assert not only(result).counted
    assert result.employees[0].employee_id == "(missing)"


# --------------------------------------------------------------------------- #
# anomaly rules: non-blocking (row still counted)
# --------------------------------------------------------------------------- #
def test_shift_longer_than_sixteen_hours_is_flagged_but_counted(audit):
    result = audit([(MON, "06:00", "23:00", "60")])  # 17 h duration
    row = only(result)
    assert rule_ids(result) == ["E006"]
    assert row.counted is True
    assert hrs(row.counted_minutes) == 16.0
    assert hrs(row.daily_ot_minutes) == 8.0
    assert row.status == "flagged"


def test_shift_exactly_sixteen_hours_is_allowed(audit):
    result = audit([(MON, "06:00", "22:00", "0")])
    assert result.anomalies == []
    assert only(result).status == "ok"


def test_max_shift_threshold_is_configurable(audit):
    config = Config(max_shift_hours=10)
    result = audit([(MON, "08:00", "19:00", "0")], config=config)
    assert rule_ids(result) == ["E006"]
    assert "10 h limit" in result.anomalies[0].message


def test_duplicate_rows_are_excluded_after_the_first(audit):
    result = audit([(MON, "09:00", "17:00", "30"), (MON, "09:00", "17:00", "30")])
    kept, duplicate = result.results
    assert kept.counted is True
    assert duplicate.counted is False
    assert [a.rule_id for a in duplicate.anomalies] == ["E007"]
    assert "row 2" in duplicate.anomalies[0].message
    assert result.totals.net_minutes == 450  # 7.5 h once, not twice
    assert result.anomalies[0].severity == "medium"


def test_duplicate_detection_normalises_break_and_time_text(audit):
    result = audit(
        [
            (MON, "09:00", "17:00", "30"),
            (MON, "9:00", "17:00", "30.0"),
        ]
    )
    assert [r.counted for r in result.results] == [True, False]
    assert rule_ids(result) == ["E007"]


def test_different_employees_doing_the_same_shift_are_not_duplicates(audit):
    result = audit([(MON, "09:00", "17:00", "0", "E-1", "One"), (MON, "09:00", "17:00", "0", "E-2", "Two")])
    assert result.anomalies == []
    assert result.totals.net_minutes == 960


def test_duplicate_on_a_weekend_is_not_counted_as_weekend_work(audit):
    result = audit([(SAT, "09:00", "13:00", "0"), (SAT, "09:00", "13:00", "0")])
    assert rule_ids(result) == ["E007", "E009"]  # medium duplicate sorts before the low flag
    assert [a.rule_id for a in result.results[0].anomalies] == ["E009"]
    assert [a.rule_id for a in result.results[1].anomalies] == ["E007"]
    assert result.results[1].counted is False
    assert result.totals.weekend_minutes == 240


def test_overlapping_shifts_count_overlap_once(audit):
    result = audit(
        [
            (MON, "09:00", "13:00", "0"),  # 4 h
            (MON, "12:00", "16:00", "0"),  # 4 h, overlaps 1 h -> credited 3 h
        ]
    )
    first, second = result.results
    assert first.anomalies == []
    assert hrs(first.counted_minutes) == 4.0
    assert hrs(second.counted_minutes) == 3.0
    assert [a.rule_id for a in second.anomalies] == ["E008"]
    assert "1.00 h" in second.anomalies[0].message
    assert hrs(result.totals.net_minutes) == 7.0
    assert result.totals.daily_ot_minutes == 0


def test_fully_covered_overlapping_shift_earns_no_hours(audit):
    result = audit([(MON, "09:00", "17:00", "0"), (MON, "10:00", "12:00", "0")])
    second = result.results[1]
    assert second.counted is True
    assert second.counted_minutes == 0
    assert [a.rule_id for a in second.anomalies] == ["E008"]
    assert hrs(result.totals.net_minutes) == 8.0


def test_shifts_on_different_days_do_not_overlap(audit):
    result = audit([(MON, "09:00", "17:00", "0"), (TUE, "09:00", "17:00", "0")])
    assert result.anomalies == []


def test_overlap_affects_night_hours_only_once(audit):
    result = audit([(MON, "21:00", "23:30", "0"), (MON, "22:00", "23:00", "0")])
    assert hrs(result.results[0].night_minutes) == 1.5
    assert result.results[1].night_minutes == 0
    assert hrs(result.totals.night_minutes) == 1.5


@pytest.mark.parametrize("bad_break", ["abc", "-15", "2.5", "30m"])
def test_invalid_break_is_flagged_and_treated_as_zero(audit, bad_break):
    result = audit([(MON, "09:00", "17:00", bad_break)])
    row = only(result)
    assert rule_ids(result) == ["E010"]
    assert row.counted is True
    assert row.shift.break_minutes == 0
    assert hrs(row.counted_minutes) == 8.0
    assert result.anomalies[0].severity == "medium"


def test_break_longer_than_shift_clamps_net_hours_to_zero(audit):
    result = audit([(MON, "09:00", "12:00", "300")])
    row = only(result)
    assert rule_ids(result) == ["E011"]
    assert row.counted is True
    assert row.net_minutes == 0
    assert row.counted_minutes == 0
    assert result.totals.net_minutes == 0
    assert result.totals.daily_ot_minutes == 0


def test_break_equal_to_shift_is_flagged_with_zero_net_hours(audit):
    result = audit([(MON, "09:00", "12:00", "180")])
    assert rule_ids(result) == ["E011"]
    assert result.totals.net_minutes == 0
    assert result.results[0].status == "flagged"


# --------------------------------------------------------------------------- #
# configurable thresholds change the outcome
# --------------------------------------------------------------------------- #
def test_custom_daily_threshold(audit):
    config = Config(daily_overtime_hours=7.5)
    result = audit([(MON, "09:00", "17:00")], config=config)  # 8 h day
    assert hrs(result.totals.daily_ot_minutes) == 0.5
    assert hrs(result.totals.regular_minutes) == 7.5


def test_custom_weekly_threshold(audit):
    config = Config(weekly_overtime_hours=32)
    result = audit([(day, "09:00", "17:00") for day in (MON, TUE, WED, THU, FRI)], config=config)
    assert hrs(result.totals.net_minutes) == 40.0
    assert hrs(result.totals.weekly_ot_minutes) == 8.0


def test_zero_daily_threshold_puts_everything_into_overtime(audit):
    config = Config(daily_overtime_hours=0)
    result = audit([(MON, "09:00", "17:00")], config=config)
    assert hrs(result.totals.daily_ot_minutes) == 8.0
    assert result.totals.regular_minutes == 0


# --------------------------------------------------------------------------- #
# aggregation, invariants and the committed demo data
# --------------------------------------------------------------------------- #
def test_totals_are_consistent_with_rows(audit):
    result = audit(
        [
            (MON, "08:00", "18:30", "30"),
            (MON, "19:00", "21:00", "0"),
            (TUE, "09:00", "17:30", "30"),
            (WED, "09:00", "", "30"),
            (SAT, "10:00", "15:00", "30"),
        ],
        config=Config(),
        source="consistent.csv",
    )
    assert result.rows_read == 5
    counted = [r for r in result.results if r.counted]
    assert result.shifts_counted == len(counted)
    assert result.shifts_excluded == result.rows_read - len(counted)
    assert result.totals.net_minutes == sum(r.counted_minutes for r in counted)
    assert result.totals.net_minutes == sum(e.net_minutes for e in result.employees)
    assert result.totals.net_minutes == (
        result.totals.regular_minutes
        + result.totals.daily_ot_minutes
        + result.totals.weekly_ot_minutes
    )
    for row in counted:
        assert row.counted_minutes == (
            row.regular_minutes + row.daily_ot_minutes + row.weekly_ot_minutes
        )
        assert row.daily_ot_minutes + row.weekly_ot_minutes <= row.counted_minutes
    assert result.source == "consistent.csv"
    assert result.period_start.isoformat() == MON
    assert result.period_end.isoformat() == SAT


def test_anomalies_are_sorted_by_severity(audit):
    result = audit(
        [
            (SAT, "09:00", "17:00"),  # E009 low
            (TUE, "09:00", "17:00", "abc"),  # E010 medium
            (WED, "09:00", ""),  # E004 high
        ]
    )
    assert rule_ids(result) == ["E004", "E010", "E009"]
    assert [a.severity for a in result.anomalies] == ["high", "medium", "low"]


def test_employee_summary_counts_and_names(audit):
    result = audit(
        [
            (MON, "09:00", "17:00", "0", "E-2", "Bo Demo"),
            (TUE, "09:00", "", "0", "E-2", "Bo Demo"),
            (MON, "09:00", "17:00", "0", "E-1", "Ada Demo"),
        ]
    )
    assert [e.employee_id for e in result.employees] == ["E-1", "E-2"]
    bo = result.employees[1]
    assert bo.employee_name == "Bo Demo"
    assert bo.days_worked == 1
    assert bo.shifts == 1
    assert bo.anomalies == 1
    assert bo.high_severity_anomalies == 1
    assert hrs(bo.net_minutes) == 8.0


def test_audit_accepts_raw_rows_from_the_loader(tmp_path):
    from pathlib import Path

    demo_path = Path(__file__).resolve().parents[1] / "examples" / "demo_timesheets.csv"
    rows = load_timesheet(demo_path)
    result = audit_rows(rows, Config(), source=str(demo_path))

    assert result.rows_read == 68
    assert result.shifts_counted == 61
    assert result.shifts_excluded == 7
    assert len(result.employees) == 7
    assert hrs(result.totals.net_minutes) == 461.0
    assert hrs(result.totals.regular_minutes) == 431.5
    assert hrs(result.totals.daily_ot_minutes) == 14.5
    assert hrs(result.totals.weekly_ot_minutes) == 15.0
    assert hrs(result.totals.weekend_minutes) == 17.0
    assert len(result.anomalies) == 15
    assert result.anomaly_counts_by_severity() == {"high": 8, "medium": 3, "low": 4}
    assert result.period_start.isoformat() == "2026-03-02"
    assert result.period_end.isoformat() == "2026-03-15"


def test_demo_covers_every_rule_in_the_rule_table():
    from pathlib import Path

    from timesheet_auditor.rules import RULES

    demo_path = Path(__file__).resolve().parents[1] / "examples" / "demo_timesheets.csv"
    result = audit_rows(load_timesheet(demo_path), Config(), source=str(demo_path))
    assert {a.rule_id for a in result.anomalies} == set(RULES)


def test_demo_rows_are_stable():
    first = demo_rows()
    second = demo_rows()
    assert first == second
    assert len(first) == 68
    assert all(isinstance(row, tuple) and len(row) == 6 for row in first)


def test_explicit_row_number_and_employee_name_preserved():
    row = make_row(42, MON, "09:00", "17:00", "0", "E-7", "Row Forty Two")
    result = audit_rows([row], Config(), source="one.csv")
    assert result.results[0].shift.row_number == 42
    assert result.employees[0].employee_name == "Row Forty Two"
    assert result.results[0].shift.raw is row


def test_weekend_minutes_equal_counted_minutes_of_weekend_shifts(audit):
    result = audit([(SAT, "09:00", "13:00", "0"), (SUN, "10:00", "14:00", "0"), (MON, "09:00", "17:00", "0")])
    assert hrs(result.totals.weekend_minutes) == 8.0
    assert hrs(result.totals.net_minutes) == 16.0
