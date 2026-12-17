"""Deterministic synthetic demo timesheet used by the README and the example report.

Every name, ID and date is invented. The rows are chosen so that a single run
exercises every rule in the engine:

* E-1001 Avery Chen  - exact 8 h days, one 10 h day, exact 40 h week (no overtime)
* E-1002 Blake Novak - split shifts, evening work (night hours), 00:00-06:00 shift
* E-1003 Casey Rivera- six-day week and Sunday work (weekly overtime, weekend)
* E-1004 Devon Okafor- two clean 40 h weeks (baseline)
* E-1005 Emery Sato  - every blocking anomaly and the edge rules
* E-1006 Finley Bauer- night shifts, bad break value, weekend work
* one row without an employee id
"""

from __future__ import annotations

import csv
from pathlib import Path

HEADER = ("employee_id", "employee_name", "date", "clock_in", "clock_out", "break_minutes")

#: Monday to Sunday of the two demo weeks (2026-03-02 is a Monday).
WEEK1 = (
    "2026-03-02",
    "2026-03-03",
    "2026-03-04",
    "2026-03-05",
    "2026-03-06",
    "2026-03-07",
    "2026-03-08",
)
WEEK2 = (
    "2026-03-09",
    "2026-03-10",
    "2026-03-11",
    "2026-03-12",
    "2026-03-13",
    "2026-03-14",
    "2026-03-15",
)

Row = tuple[str, str, str, str, str, str]


def demo_rows() -> list[Row]:
    """Return the demo rows in source order (employee, then date)."""
    rows: list[Row] = []

    # E-1001: standard 09:00-17:30 with 30 min break = 8.00 h; one 10 h day in week 2.
    for day in (*WEEK1[:5], *WEEK2[1:5]):
        rows.append(("E-1001", "Avery Chen", day, "09:00", "17:30", "30"))
    rows.append(("E-1001", "Avery Chen", WEEK2[0], "08:00", "18:30", "30"))

    # E-1002: split shift on Monday, evening shifts, and an early-morning night shift.
    rows.append(("E-1002", "Blake Novak", WEEK1[0], "08:00", "12:00", "0"))
    rows.append(("E-1002", "Blake Novak", WEEK1[0], "13:00", "17:30", "0"))
    rows.append(("E-1002", "Blake Novak", WEEK1[1], "08:00", "16:30", "30"))
    rows.append(("E-1002", "Blake Novak", WEEK1[2], "20:00", "23:30", "0"))
    rows.append(("E-1002", "Blake Novak", WEEK1[3], "14:00", "23:00", "30"))
    rows.append(("E-1002", "Blake Novak", WEEK1[4], "08:00", "16:30", "30"))
    for day in WEEK2[:3]:
        rows.append(("E-1002", "Blake Novak", day, "08:00", "16:30", "30"))
    rows.append(("E-1002", "Blake Novak", WEEK2[3], "00:00", "06:00", "0"))
    rows.append(("E-1002", "Blake Novak", WEEK2[4], "08:00", "16:30", "30"))

    # E-1003: Monday-Saturday in week 1 (48 h) and a Sunday shift in week 2.
    for day in WEEK1[:6]:
        rows.append(("E-1003", "Casey Rivera", day, "08:00", "16:30", "30"))
    for day in WEEK2[:5]:
        rows.append(("E-1003", "Casey Rivera", day, "08:00", "16:30", "30"))
    rows.append(("E-1003", "Casey Rivera", WEEK2[6], "10:00", "15:00", "30"))

    # E-1004: two clean 40 h weeks.
    for day in (*WEEK1[:5], *WEEK2[:5]):
        rows.append(("E-1004", "Devon Okafor", day, "09:00", "17:30", "30"))

    # E-1005: one row per anomaly type plus a 17 h shift and a 00:00-06:00 shift.
    rows.append(("E-1005", "Emery Sato", WEEK1[0], "09:00", "17:30", "30"))
    rows.append(("E-1005", "Emery Sato", WEEK1[1], "09:00", "", "30"))  # E004
    rows.append(("E-1005", "Emery Sato", WEEK1[2], "09:00", "08:30", "30"))  # E005
    rows.append(("E-1005", "Emery Sato", "2026-13-45", "09:00", "17:30", "30"))  # E001
    rows.append(("E-1005", "Emery Sato", WEEK1[4], "06:00", "23:30", "30"))  # E006
    rows.append(("E-1005", "Emery Sato", WEEK2[0], "09:00", "17:30", "30"))
    rows.append(("E-1005", "Emery Sato", WEEK2[0], "09:00", "17:30", "30"))  # E007
    rows.append(("E-1005", "Emery Sato", WEEK2[1], "09:00", "18:00", "30"))
    rows.append(("E-1005", "Emery Sato", WEEK2[1], "17:30", "20:00", "0"))  # E008
    rows.append(("E-1005", "Emery Sato", WEEK2[2], "25:99", "17:30", "30"))  # E002
    rows.append(("E-1005", "Emery Sato", WEEK2[3], "00:00", "06:00", "0"))
    rows.append(("E-1005", "Emery Sato", WEEK2[4], "", "17:00", "0"))  # E003
    rows.append(("E-1005", "Emery Sato", WEEK2[5], "10:00", "15:00", "600"))  # E011

    # E-1006: night shifts 00:00-08:00, a non-numeric break, and Saturday work.
    for day in WEEK1[:4]:
        rows.append(("E-1006", "Finley Bauer", day, "00:00", "08:00", "30"))
    rows.append(("E-1006", "Finley Bauer", WEEK1[4], "09:00", "17:30", "30"))
    rows.append(("E-1006", "Finley Bauer", WEEK1[5], "10:00", "14:30", "thirty"))  # E010
    for day in WEEK2[:5]:
        rows.append(("E-1006", "Finley Bauer", day, "09:00", "17:30", "30"))

    # E-012: a row without an employee id cannot be attributed.
    rows.append(("", "Unassigned (demo)", WEEK2[2], "09:00", "17:00", "0"))

    return rows


def demo_csv_text() -> str:
    """Return the demo timesheet as CSV text (LF line endings)."""
    lines = [",".join(HEADER)]
    for row in demo_rows():
        lines.append(",".join(row))
    return "\n".join(lines) + "\n"


def write_demo_csv(path: str | Path) -> int:
    """Write the demo CSV to ``path`` and return the number of data rows."""
    destination = Path(path)
    if destination.parent and not destination.parent.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
    rows = demo_rows()
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(HEADER)
        writer.writerows(rows)
    return len(rows)
