from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:  # allow tests to run from a plain checkout
    sys.path.insert(0, str(SRC))

from timesheet_auditor.config import Config  # noqa: E402
from timesheet_auditor.models import RawRow  # noqa: E402
from timesheet_auditor.rules import audit_rows  # noqa: E402

EMP_ID = "E-1"
EMP_NAME = "Test Employee"


def make_row(
    row_number: int,
    day: str,
    clock_in: str,
    clock_out: str,
    break_minutes: str = "0",
    employee_id: str = EMP_ID,
    employee_name: str = EMP_NAME,
) -> RawRow:
    """Build a RawRow with explicit row number and employee."""
    return RawRow(
        row_number=row_number,
        employee_id=employee_id,
        employee_name=employee_name,
        date=day,
        clock_in=clock_in,
        clock_out=clock_out,
        break_minutes=break_minutes,
    )


@pytest.fixture
def audit():
    """Run an audit over compact tuples: (date, in, out[, break[, emp_id[, name]]])."""

    def _audit(specs, config: Config | None = None, source: str = "<test>"):
        rows: list[RawRow] = []
        for index, spec in enumerate(specs, start=2):
            day, clock_in, clock_out = spec[0], spec[1], spec[2]
            break_minutes = spec[3] if len(spec) > 3 else "0"
            employee_id = spec[4] if len(spec) > 4 else EMP_ID
            employee_name = spec[5] if len(spec) > 5 else EMP_NAME
            rows.append(
                make_row(
                    index,
                    day,
                    clock_in,
                    clock_out,
                    break_minutes,
                    employee_id,
                    employee_name,
                )
            )
        return audit_rows(rows, config or Config(), source=source)

    return _audit


@pytest.fixture
def write_csv(tmp_path):
    """Write CSV text to a temporary file and return its path."""

    def _write(text: str, name: str = "timesheet.csv") -> Path:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        return path

    return _write
