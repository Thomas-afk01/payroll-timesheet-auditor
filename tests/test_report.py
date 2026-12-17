from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from timesheet_auditor.config import Config
from timesheet_auditor.loader import load_timesheet
from timesheet_auditor.report import (
    ANOMALY_HEADERS,
    DAILY_HEADERS,
    EMPLOYEE_HEADERS,
    build_workbook,
    write_report,
)
from timesheet_auditor.rules import audit_rows

from .conftest import make_row

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_timesheets.csv"
GENERATED = datetime(2026, 3, 16, 9, 30, 0, tzinfo=UTC)


@pytest.fixture
def demo_result():
    rows = load_timesheet(DEMO)
    return audit_rows(rows, Config(), source="examples/demo_timesheets.csv", generated_at=GENERATED)


@pytest.fixture
def demo_book(demo_result):
    return build_workbook(demo_result)


def metric(ws, label: str):
    """Return the value cell next to a Summary label."""
    for row in ws.iter_rows(min_col=1, max_col=2, values_only=True):
        if row[0] == label:
            return row[1]
    raise AssertionError(f"label {label!r} not found on Summary")


def rows_as_lists(ws):
    return [list(row) for row in ws.iter_rows(values_only=True)]


def test_workbook_has_the_four_sheets_in_order(demo_book):
    assert demo_book.sheetnames == ["Summary", "Daily Detail", "Anomalies", "Employees"]


def test_workbook_properties_are_set(demo_book):
    assert demo_book.properties.title == "Payroll Timesheet Audit Report"
    assert demo_book.properties.creator == "payroll-timesheet-auditor"


def test_summary_overview_metrics(demo_book):
    ws = demo_book["Summary"]
    assert ws["A1"].value == "Payroll Timesheet Audit Report"
    assert "examples/demo_timesheets.csv" in ws["A2"].value
    assert "2026-03-16 09:30:00 UTC" in ws["A2"].value

    assert metric(ws, "Source file") == "examples/demo_timesheets.csv"
    assert metric(ws, "Rows read") == 68
    assert metric(ws, "Shifts counted") == 61
    assert metric(ws, "Shifts excluded") == 7
    assert metric(ws, "Employees") == 7
    assert metric(ws, "Period start") == "2026-03-02"
    assert metric(ws, "Period end") == "2026-03-15"
    assert metric(ws, "Total net hours") == 461.0
    assert metric(ws, "Regular hours") == 431.5
    assert metric(ws, "Daily overtime hours") == 14.5
    assert metric(ws, "Weekly overtime hours") == 15.0
    assert metric(ws, "Total overtime hours") == 29.5
    assert metric(ws, "Night hours (night window)") == 39.0
    assert metric(ws, "Weekend hours") == 17.0
    assert metric(ws, "Anomalies (high)") == 8
    assert metric(ws, "Anomalies (medium)") == 3
    assert metric(ws, "Anomalies (low)") == 4
    assert metric(ws, "Anomalies (total)") == 15


def test_summary_lists_anomalies_by_rule_and_applied_config(demo_book):
    ws = demo_book["Summary"]
    values = rows_as_lists(ws)
    by_rule = {}
    for index, row in enumerate(values):
        if row[:4] == ["Rule ID", "Rule", "Severity", "Count"]:
            for rule_row in values[index + 1 :]:
                if not rule_row[0] or not str(rule_row[0]).startswith("E0"):
                    break
                by_rule[rule_row[0]] = (rule_row[1], rule_row[2], rule_row[3])
            break
    assert by_rule["E009"] == ("WEEKEND_WORK", "low", 4)
    assert by_rule["E006"] == ("SHIFT_EXCEEDS_MAX_HOURS", "high", 1)
    assert by_rule["E007"] == ("DUPLICATE_ROW", "medium", 1)
    assert len(by_rule) == 12

    config_index = next(i for i, row in enumerate(values) if row[0] == "Applied configuration")
    config = {row[0]: row[1] for row in values[config_index + 2 :] if row[0]}
    assert config["daily_overtime_hours"] == "8.0"
    assert config["weekly_overtime_hours"] == "40.0"
    assert config["night_start"] == "22:00"
    assert config["night_end"] == "06:00"
    assert config["max_shift_hours"] == "16.0"
    assert config["weekend_days"] == "Sat, Sun"


def test_summary_number_formats(demo_book):
    ws = demo_book["Summary"]
    for row in ws.iter_rows(min_col=1, max_col=2):
        if row[0].value == "Total net hours":
            assert row[1].number_format == "0.00"
            break
    else:  # pragma: no cover
        pytest.fail("Total net hours not found")


def test_daily_detail_structure(demo_book, demo_result):
    ws = demo_book["Daily Detail"]
    header = [cell.value for cell in ws[1]]
    assert header == DAILY_HEADERS
    assert ws.max_row == 1 + len(demo_result.results) + 1  # header + rows + total
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == f"A1:R{1 + len(demo_result.results)}"
    assert [cell.value for cell in ws[2]][:8] == [
        "2026-03-02",
        "Mon",
        "2026-W10",
        "E-1001",
        "Avery Chen",
        "09:00",
        "17:30",
        30,
    ]
    assert [cell.value for cell in ws[2]][8:17] == [
        8.5,
        8.0,
        8.0,
        8.0,
        0.0,
        0.0,
        0.0,
        "no",
        "ok",
    ]
    total_row = [cell.value for cell in ws[ws.max_row]]
    assert total_row[0] == "TOTAL"
    assert total_row[10] == 461.0
    assert total_row[11] == 431.5
    assert total_row[12] == 14.5
    assert total_row[13] == 15.0
    assert total_row[14] == 39.0
    assert ws.cell(row=2, column=9).number_format == "0.00"


def test_daily_detail_marks_excluded_and_flagged_rows(demo_book):
    ws = demo_book["Daily Detail"]
    rows = rows_as_lists(ws)
    statuses = {}
    for row in rows[1:-1]:
        statuses.setdefault(row[16], []).append(row)
    assert len(statuses["excluded"]) == 7
    assert len(statuses["flagged"]) == 4
    # the duplicate of Emery Sato's Monday shift earns no hours
    duplicate = next(r for r in statuses["excluded"] if r[17] == "E007")
    assert duplicate[3] == "E-1005"
    assert duplicate[10] == 0.0
    # the overlapping shift is flagged and counted for its non-overlapping part only
    overlap = next(r for r in rows[1:-1] if r[17] == "E008")
    assert overlap[16] == "flagged"
    assert overlap[10] == 2.0
    assert overlap[9] == 2.5
    # the long shift stays in the totals and carries the E006 flag
    long_shift = next(r for r in rows[1:-1] if r[17] == "E006")
    assert long_shift[8] == 17.5  # 06:00-23:30 duration
    assert long_shift[10] == 17.0  # minus the 30 min break
    assert long_shift[12] == 9.0  # 17 h day -> 9 h daily overtime


def test_anomalies_sheet_lists_every_anomaly(demo_book, demo_result):
    ws = demo_book["Anomalies"]
    assert [cell.value for cell in ws[1]] == ANOMALY_HEADERS
    assert ws.max_row == len(demo_result.anomalies) + 1
    rows = rows_as_lists(ws)[1:]
    assert [r[0] for r in rows] == [a.rule_id for a in demo_result.anomalies]
    assert {r[2] for r in rows} == {"high", "medium", "low"}
    assert rows[0][0] == "E004"
    assert rows[0][3] == 46
    assert rows[0][7] == "clock_out is missing"
    assert all(r[7] for r in rows)
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:H16"


def test_anomaly_severity_cells_are_coloured(demo_book):
    ws = demo_book["Anomalies"]
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        severity = row[2].value
        fill = row[2].fill.fgColor.rgb
        if severity == "high":
            assert fill.endswith("FFC7CE")
        elif severity == "medium":
            assert fill.endswith("FFEB9C")
        elif severity == "low":
            assert fill.endswith("DDEBF7")


def test_employees_sheet_values_and_total(demo_book):
    ws = demo_book["Employees"]
    assert [cell.value for cell in ws[1]] == EMPLOYEE_HEADERS
    rows = rows_as_lists(ws)
    assert len(rows) == 1 + 7 + 1
    by_id = {row[0]: row for row in rows[1:-1]}
    assert by_id["E-1003"][2] == 12  # days worked
    assert by_id["E-1003"][5] == 80.0  # regular
    assert by_id["E-1003"][7] == 12.5  # weekly overtime
    assert by_id["E-1003"][10] == 12.5  # weekend hours
    assert by_id["E-1006"][9] == 24.0  # night hours
    assert by_id["E-1005"][12] == 10  # anomalies
    assert by_id["E-1005"][13] == 7  # high severity anomalies
    assert by_id["E-1004"][5:9] == [80.0, 0.0, 0.0, 0.0]
    assert round(by_id["E-1004"][11], 4) == 0.0
    total = rows[-1]
    assert total[0] == "TOTAL"
    assert total[4] == 461.0
    assert total[8] == 29.5
    assert total[12] == 15
    assert total[13] == 8
    assert ws.cell(row=3, column=12).number_format == "0.0%"


def test_write_report_creates_parent_directories(demo_result, tmp_path):
    target = tmp_path / "nested" / "deeper" / "report.xlsx"
    written = write_report(demo_result, target)
    assert written == target
    assert target.is_file()
    reopened = load_workbook(target)
    assert reopened.sheetnames == ["Summary", "Daily Detail", "Anomalies", "Employees"]
    assert reopened["Summary"]["A1"].value == "Payroll Timesheet Audit Report"


def test_clean_timesheet_has_no_anomaly_rows():
    rows = [
        make_row(2, "2026-03-02", "09:00", "17:30", "30", "E-1", "Ada Demo"),
        make_row(3, "2026-03-03", "09:00", "17:30", "30", "E-1", "Ada Demo"),
    ]
    result = audit_rows(rows, Config(), source="clean.csv", generated_at=GENERATED)
    book = build_workbook(result)

    anomalies_ws = book["Anomalies"]
    assert [cell.value for cell in anomalies_ws[1]] == ANOMALY_HEADERS
    assert anomalies_ws.max_row == 2
    assert "No anomalies detected" in anomalies_ws["A2"].value

    summary_values = rows_as_lists(book["Summary"])
    labels = [row[0] for row in summary_values]
    assert "No anomalies detected in this timesheet." in labels
    assert metric(book["Summary"], "Anomalies (total)") == 0
    assert metric(book["Summary"], "Total overtime hours") == 0.0

    # Employees sheet still totals correctly: header + 1 employee + total
    employees = rows_as_lists(book["Employees"])
    assert len(employees) == 3
    assert employees[-1][4] == 16.0


def test_report_handles_a_file_with_only_excluded_rows():
    rows = [make_row(2, "2026-03-02", "09:00", "", "0", "E-1", "Ada Demo")]
    result = audit_rows(rows, Config(), source="broken.csv", generated_at=GENERATED)
    book = build_workbook(result)
    assert metric(book["Summary"], "Shifts excluded") == 1
    assert metric(book["Summary"], "Period start") == "2026-03-02"
    assert book["Daily Detail"].max_row == 3
    assert book["Employees"].max_row == 3


def test_daily_detail_status_fills(demo_book):
    ws = demo_book["Daily Detail"]
    status_col = DAILY_HEADERS.index("Status") + 1
    seen = {}
    for row_index in range(2, ws.max_row):
        cell = ws.cell(row=row_index, column=status_col)
        seen.setdefault(str(cell.value), cell.fill.fgColor.rgb)
    assert seen["excluded"].endswith("F2F2F2")
    assert seen["flagged"].endswith("FFF2CC")
    assert seen["ok"] in ("00000000", None)
