from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from timesheet_auditor import __version__
from timesheet_auditor.cli import main
from timesheet_auditor.demo import demo_csv_text

CLEAN_CSV = (
    "employee_id,employee_name,date,clock_in,clock_out,break_minutes\n"
    "E-1,Ada Demo,2026-03-02,09:00,17:30,30\n"
    "E-2,Bo Demo,2026-03-02,09:00,17:30,30\n"
)
ANOMALY_CSV = CLEAN_CSV + "E-3,Cy Demo,2026-03-03,09:00,,30\n"


@pytest.fixture
def csv_file(tmp_path):
    def _write(text: str, name: str = "timesheet.csv") -> Path:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        return path

    return _write


def test_clean_input_exits_zero_and_writes_report(tmp_path, csv_file, capsys):
    source = csv_file(CLEAN_CSV)
    output = tmp_path / "report.xlsx"
    code = main([str(source), "-o", str(output)])
    captured = capsys.readouterr()

    assert code == 0
    assert output.is_file()
    assert "No anomalies detected." in captured.out
    assert "Report written to:" in captured.out
    assert "Employees" in captured.out
    assert captured.err == ""
    workbook = load_workbook(output)
    assert workbook.sheetnames == ["Summary", "Daily Detail", "Anomalies", "Employees"]
    assert workbook["Summary"]["A1"].value == "Payroll Timesheet Audit Report"


def test_anomalies_without_flag_still_exit_zero(tmp_path, csv_file, capsys):
    source = csv_file(ANOMALY_CSV)
    output = tmp_path / "report.xlsx"
    code = main([str(source), "-o", str(output)])
    captured = capsys.readouterr()
    assert code == 0
    assert "Anomalies (1" in captured.out
    assert "E004" in captured.out
    assert output.is_file()


def test_fail_on_anomalies_exits_one_but_still_writes_report(tmp_path, csv_file, capsys):
    source = csv_file(ANOMALY_CSV)
    output = tmp_path / "report.xlsx"
    code = main([str(source), "-o", str(output), "--fail-on-anomalies"])
    captured = capsys.readouterr()
    assert code == 1
    assert output.is_file()
    assert "Anomalies (1" in captured.out


def test_fail_on_anomalies_with_clean_input_exits_zero(tmp_path, csv_file):
    source = csv_file(CLEAN_CSV)
    assert main([str(source), "-o", str(tmp_path / "r.xlsx"), "--fail-on-anomalies"]) == 0


def test_demo_with_fail_on_anomalies_exits_one(tmp_path, capsys):
    output = tmp_path / "demo.xlsx"
    code = main(
        [
            str(Path(__file__).resolve().parents[1] / "examples" / "demo_timesheets.csv"),
            "-o",
            str(output),
            "--fail-on-anomalies",
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "Anomalies (15: high 8, medium 3, low 4)" in captured.out
    assert output.is_file()


def test_missing_input_file_exits_two(tmp_path, capsys):
    code = main([str(tmp_path / "absent.csv"), "-o", str(tmp_path / "r.xlsx")])
    captured = capsys.readouterr()
    assert code == 2
    assert "input file not found" in captured.err
    assert not (tmp_path / "r.xlsx").exists()


def test_no_arguments_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main([])
    assert excinfo.value.code == 2
    assert "required" in capsys.readouterr().err


def test_missing_column_exits_two(tmp_path, csv_file, capsys):
    source = csv_file("employee_id,date,clock_in\nE-1,2026-03-02,09:00\n")
    code = main([str(source), "-o", str(tmp_path / "r.xlsx")])
    captured = capsys.readouterr()
    assert code == 2
    assert "missing required column" in captured.err
    assert "clock_out" in captured.err


def test_unsupported_input_type_exits_two(tmp_path, csv_file, capsys):
    source = csv_file("hello", "notes.txt")
    assert main([str(source)]) == 2
    assert "unsupported file type" in capsys.readouterr().err


def test_invalid_config_exits_two(tmp_path, csv_file, capsys):
    source = csv_file(CLEAN_CSV)
    config = tmp_path / "bad.json"
    config.write_text(json.dumps({"daily_overtime": 7}), encoding="utf-8")
    code = main([str(source), "-o", str(tmp_path / "r.xlsx"), "-c", str(config)])
    captured = capsys.readouterr()
    assert code == 2
    assert "unknown config setting" in captured.err
    assert not (tmp_path / "r.xlsx").exists()


def test_missing_config_file_exits_two(tmp_path, csv_file, capsys):
    source = csv_file(CLEAN_CSV)
    code = main([str(source), "-c", str(tmp_path / "absent.yaml"), "-o", str(tmp_path / "r.xlsx")])
    assert code == 2
    assert "config file not found" in capsys.readouterr().err


def test_json_config_changes_totals(tmp_path, csv_file):
    source = csv_file(CLEAN_CSV)
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"daily_overtime_hours": 7}), encoding="utf-8")
    output = tmp_path / "report.xlsx"
    assert main([str(source), "-o", str(output), "-c", str(config)]) == 0

    workbook = load_workbook(output)
    summary = workbook["Summary"]
    metrics = {row[0]: row[1] for row in summary.iter_rows(min_col=1, max_col=2, values_only=True)}
    assert metrics["Daily overtime hours"] == 2.0  # two 8 h shifts, 1 h each over 7 h
    assert metrics["Regular hours"] == 14.0
    assert metrics["Total overtime hours"] == 2.0


def test_yaml_config_is_supported(tmp_path, csv_file):
    source = csv_file(CLEAN_CSV)
    config = tmp_path / "config.yaml"
    config.write_text(
        "# 7 h days, weekend on Friday only\n"
        "daily_overtime_hours: 7\n"
        "weekend_days: [fri]\n",
        encoding="utf-8",
    )
    output = tmp_path / "report.xlsx"
    assert main([str(source), "-o", str(output), "-c", str(config)]) == 0
    summary = load_workbook(output)["Summary"]
    metrics = {row[0]: row[1] for row in summary.iter_rows(min_col=1, max_col=2, values_only=True)}
    assert metrics["Daily overtime hours"] == 2.0
    assert metrics["Night hours (night window)"] == 0.0


def test_quiet_prints_a_single_line(tmp_path, csv_file, capsys):
    source = csv_file(ANOMALY_CSV)
    code = main([str(source), "-o", str(tmp_path / "r.xlsx"), "--quiet"])
    output = capsys.readouterr().out
    assert code == 0
    lines = output.strip().splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("Report: ")
    assert "counted: 2" in lines[0]
    assert "excluded: 1" in lines[0]
    assert "anomalies: 1" in lines[0]


def test_default_output_is_audit_report_xlsx_in_cwd(tmp_path, csv_file, monkeypatch, capsys):
    source = csv_file(CLEAN_CSV, "elsewhere.csv")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    assert main([str(source)]) == 0
    assert (workdir / "audit_report.xlsx").is_file()
    assert "audit_report.xlsx" in capsys.readouterr().out


def test_output_directory_is_created(tmp_path, csv_file):
    source = csv_file(CLEAN_CSV)
    output = tmp_path / "deep" / "nested" / "report.xlsx"
    assert main([str(source), "-o", str(output)]) == 0
    assert output.is_file()


def test_unwritable_output_exits_two(tmp_path, csv_file, capsys):
    source = csv_file(CLEAN_CSV)
    code = main([str(source), "-o", str(tmp_path)])  # a directory, not a file
    assert code == 2
    assert "cannot write report" in capsys.readouterr().err


def test_generate_demo_is_deterministic(tmp_path, capsys):
    target = tmp_path / "demo.csv"
    assert main(["--generate-demo", str(target)]) == 0
    first = target.read_text(encoding="utf-8")
    assert first == demo_csv_text()
    assert first.count("\n") == 69  # header + 68 rows
    captured = capsys.readouterr()
    assert "68 rows" in captured.out

    assert main(["--generate-demo", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == first


def test_generate_demo_and_audit_in_one_run(tmp_path, capsys):
    target = tmp_path / "demo.csv"
    output = tmp_path / "report.xlsx"
    code = main(["--generate-demo", str(target), str(target), "-o", str(output), "--quiet"])
    captured = capsys.readouterr()
    assert code == 0
    assert output.is_file()
    assert "counted: 61" in captured.out
    assert "anomalies: 15" in captured.out


def test_xlsx_input_works_end_to_end(tmp_path, capsys):
    source = tmp_path / "timesheet.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["employee_id", "employee_name", "date", "clock_in", "clock_out", "break_minutes"])
    sheet.append(["E-1", "Ada Demo", date(2026, 3, 2), time(9, 0), time(17, 30), 30])
    sheet.append(["E-1", "Ada Demo", date(2026, 3, 7), time(9, 0), time(17, 30), 30])
    workbook.save(source)

    output = tmp_path / "report.xlsx"
    code = main([str(source), "-o", str(output), "--fail-on-anomalies"])
    captured = capsys.readouterr()
    assert code == 1  # Saturday work is an anomaly
    assert "E009" in captured.out
    report = load_workbook(output)
    assert report["Daily Detail"].max_row == 4
    assert report["Anomalies"].max_row == 2


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_help_lists_the_documented_flags(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    text = capsys.readouterr().out
    for flag in ("--output", "--config", "--fail-on-anomalies", "--generate-demo", "--quiet"):
        assert flag in text
