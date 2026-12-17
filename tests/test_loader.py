from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path

import pytest
from openpyxl import Workbook

from timesheet_auditor.demo import demo_csv_text, demo_rows
from timesheet_auditor.loader import LoadError, load_timesheet

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_load_csv_basic(write_csv):
    path = write_csv(
        "employee_id,employee_name,date,clock_in,clock_out,break_minutes\n"
        "E-1,Ada Demo,2026-03-02,09:00,17:30,30\n"
        "E-1,Ada Demo,2026-03-03,09:00,17:30,\n"
    )
    rows = load_timesheet(path)
    assert len(rows) == 2
    first = rows[0]
    assert first.row_number == 2
    assert first.employee_id == "E-1"
    assert first.employee_name == "Ada Demo"
    assert first.date == "2026-03-02"
    assert (first.clock_in, first.clock_out, first.break_minutes) == ("09:00", "17:30", "30")
    assert rows[1].row_number == 3
    assert rows[1].break_minutes == ""


def test_load_csv_accepts_header_aliases_and_extra_columns(write_csv):
    path = write_csv(
        "Employee ID,Name,Work Date,Clock-In,Clock-Out,Break,Cost Centre\n"
        "E-9,Ada Demo,2026-03-02,09:00,17:30,30,CC-1\n"
    )
    rows = load_timesheet(path)
    assert rows[0].employee_id == "E-9"
    assert rows[0].employee_name == "Ada Demo"
    assert rows[0].break_minutes == "30"


def test_load_csv_without_optional_columns(write_csv):
    path = write_csv(
        "employee_id,date,clock_in,clock_out\n"
        "E-1,2026-03-02,09:00,17:30\n"
    )
    rows = load_timesheet(path)
    assert rows[0].employee_name == ""
    assert rows[0].break_minutes == ""


def test_load_csv_skips_blank_lines_and_bom(write_csv, tmp_path):
    path = tmp_path / "bom.csv"
    path.write_text(
        "\ufeffemployee_id,employee_name,date,clock_in,clock_out,break_minutes\n"
        "E-1,Ada Demo,2026-03-02,09:00,17:30,30\n"
        "\n"
        "E-2,Bo Demo,2026-03-02,09:00,17:30,0\n",
        encoding="utf-8",
    )
    rows = load_timesheet(path)
    assert [r.row_number for r in rows] == [2, 4]
    assert [r.employee_id for r in rows] == ["E-1", "E-2"]


def test_missing_required_column_names_the_problem(write_csv):
    path = write_csv("employee_id,date,clock_in\nE-1,2026-03-02,09:00\n")
    with pytest.raises(LoadError) as excinfo:
        load_timesheet(path)
    message = str(excinfo.value)
    assert "clock_out" in message
    assert "missing required column" in message


def test_header_only_file_is_rejected(write_csv):
    path = write_csv("employee_id,employee_name,date,clock_in,clock_out,break_minutes\n")
    with pytest.raises(LoadError, match="no data rows"):
        load_timesheet(path)


def test_empty_file_is_rejected(write_csv):
    path = write_csv("")
    with pytest.raises(LoadError, match="empty"):
        load_timesheet(path)


def test_unsupported_suffix_is_rejected(write_csv):
    path = write_csv("employee_id,date,clock_in,clock_out\nE-1,2026-03-02,09:00,17:30\n", "sheet.txt")
    with pytest.raises(LoadError, match="unsupported file type"):
        load_timesheet(path)


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(LoadError, match="not found"):
        load_timesheet(tmp_path / "absent.csv")


def test_load_xlsx_with_native_cells(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["employee_id", "employee_name", "date", "clock_in", "clock_out", "break_minutes"])
    sheet.append(["E-1", "Ada Demo", date(2026, 3, 2), time(9, 0), time(17, 30), 30])
    sheet.append(["E-2", "Bo Demo", datetime(2026, 3, 3), 0.375, 0.75, None])
    path = tmp_path / "timesheet.xlsx"
    workbook.save(path)

    rows = load_timesheet(path)
    assert len(rows) == 2
    assert rows[0].date == "2026-03-02"
    assert rows[0].clock_in == "09:00"
    assert rows[0].clock_out == "17:30"
    assert rows[0].break_minutes == "30"
    assert rows[1].date == "2026-03-03"
    assert rows[1].clock_in == "09:00"
    assert rows[1].clock_out == "18:00"
    assert rows[1].break_minutes == ""


def test_corrupt_xlsx_is_rejected(tmp_path):
    path = tmp_path / "broken.xlsx"
    path.write_text("not a workbook", encoding="utf-8")
    with pytest.raises(LoadError, match="cannot open workbook"):
        load_timesheet(path)


def test_committed_demo_csv_matches_generator():
    committed = (EXAMPLES / "demo_timesheets.csv").read_text(encoding="utf-8")
    assert committed == demo_csv_text()
    rows = load_timesheet(EXAMPLES / "demo_timesheets.csv")
    assert len(rows) == len(demo_rows())
