"""Read timesheets from CSV and XLSX into :class:`RawRow` records.

The loader never interprets dates or times beyond normalising spreadsheet cell
types to text; parsing and validation belong to the rules engine so that bad
cells become reportable anomalies with a row number instead of crashes.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .models import RawRow
from .parsing import format_hhmm


class LoadError(ValueError):
    """Raised when an input file is missing, unreadable or structurally unusable."""


#: canonical column -> accepted header spellings (normalised: lowercase, `_` separators)
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "employee_id": ("employee_id", "employee", "emp_id", "id", "staff_id"),
    "employee_name": ("employee_name", "name", "employee_full_name", "full_name", "emp_name"),
    "date": ("date", "work_date", "shift_date", "day"),
    "clock_in": ("clock_in", "in", "start", "start_time", "time_in", "clockin"),
    "clock_out": ("clock_out", "out", "end", "end_time", "time_out", "clockout"),
    "break_minutes": ("break_minutes", "break", "break_min", "break_mins", "unpaid_break_minutes"),
}

REQUIRED_COLUMNS = ("employee_id", "date", "clock_in", "clock_out")
OPTIONAL_COLUMNS = ("employee_name", "break_minutes")

SUPPORTED_SUFFIXES = (".csv", ".xlsx", ".xlsm")


def _normalise_header(value: Any) -> str:
    if value is None:
        return ""
    return "_".join(str(value).strip().lower().replace("-", " ").replace("/", " ").split())


def _build_column_map(headers: list[str]) -> dict[str, int]:
    """Map canonical column names to header indexes; raise on missing columns."""
    normalised = [_normalise_header(h) for h in headers]
    mapping: dict[str, int] = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for index, header in enumerate(normalised):
            if header in aliases:
                mapping[canonical] = index
                break
    missing = [c for c in REQUIRED_COLUMNS if c not in mapping]
    if missing:
        found = ", ".join(h for h in normalised if h) or "(none)"
        raise LoadError(
            "missing required column(s): "
            + ", ".join(missing)
            + f". Expected headers: {', '.join(REQUIRED_COLUMNS)} "
            + "(optional: employee_name, break_minutes); found: "
            + found
        )
    return mapping


def _cell_to_text(value: Any, canonical: str) -> str:
    """Normalise a CSV or spreadsheet cell to the text the engine parses."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        if canonical == "date":
            return value.date().isoformat()
        if canonical in ("clock_in", "clock_out"):
            return f"{value.hour:02d}:{value.minute:02d}"
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return f"{value.hour:02d}:{value.minute:02d}"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        # Excel stores times as a fraction of a day when a cell is unformatted.
        if canonical in ("clock_in", "clock_out") and 0 <= value < 1:
            return format_hhmm(round(value * 24 * 60))
        if value.is_integer():
            return str(int(value))
        return repr(value)
    if isinstance(value, int):
        return str(value)
    return str(value).strip()


def _rows_from_cells(
    rows: list[tuple[int, list[Any]]],
    *,
    source: Path,
) -> list[RawRow]:
    """Turn ``(row_number, cells)`` pairs into RawRows using the first non-empty row as header."""
    header_index: int | None = None
    headers: list[str] = []
    for position, (_row_number, cells) in enumerate(rows):
        if any(str(c).strip() for c in cells if c is not None):
            header_index = position
            headers = ["" if c is None else str(c) for c in cells]
            break
    if header_index is None:
        raise LoadError(f"{source}: file is empty")

    column_map = _build_column_map(headers)
    records: list[RawRow] = []
    for row_number, cells in rows[header_index + 1 :]:
        if not any(str(c).strip() for c in cells if c is not None):
            continue  # skip fully blank rows

        def get(canonical: str, cells: list[Any] = cells) -> str:
            index = column_map.get(canonical)
            if index is None or index >= len(cells):
                return ""
            return _cell_to_text(cells[index], canonical)

        records.append(
            RawRow(
                row_number=row_number,
                employee_id=get("employee_id"),
                employee_name=get("employee_name"),
                date=get("date"),
                clock_in=get("clock_in"),
                clock_out=get("clock_out"),
                break_minutes=get("break_minutes"),
            )
        )
    return records


def _read_csv(path: Path) -> list[RawRow]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = path.read_text(encoding="latin-1")
        except OSError as exc:  # pragma: no cover - defensive
            raise LoadError(f"cannot read {path}: {exc}") from exc
    except OSError as exc:
        raise LoadError(f"cannot read {path}: {exc}") from exc

    rows: list[tuple[int, list[Any]]] = []
    try:
        reader = csv.reader(text.splitlines())
        for row_number, cells in enumerate(reader, start=1):
            rows.append((row_number, list(cells)))
    except csv.Error as exc:
        raise LoadError(f"{path}: malformed CSV: {exc}") from exc
    return _rows_from_cells(rows, source=path)


def _read_xlsx(path: Path) -> list[RawRow]:
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises several unrelated types for bad files
        raise LoadError(f"cannot open workbook {path}: {exc}") from exc
    try:
        if not workbook.worksheets:
            raise LoadError(f"{path}: workbook contains no worksheets")
        worksheet = workbook.worksheets[0]
        rows: list[tuple[int, list[Any]]] = []
        for row_number, values in enumerate(worksheet.iter_rows(values_only=True), start=1):
            rows.append((row_number, list(values)))
    finally:
        workbook.close()
    return _rows_from_cells(rows, source=path)


def load_timesheet(path: str | Path) -> list[RawRow]:
    """Load a CSV or XLSX timesheet. Raises :class:`LoadError` on structural problems."""
    file_path = Path(path)
    if not file_path.exists():
        raise LoadError(f"input file not found: {file_path}")
    if not file_path.is_file():
        raise LoadError(f"input path is not a file: {file_path}")
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise LoadError(
            f"unsupported file type {file_path.suffix!r} for {file_path}; "
            f"supported: {', '.join(SUPPORTED_SUFFIXES)}"
        )
    records = _read_csv(file_path) if suffix == ".csv" else _read_xlsx(file_path)
    if not records:
        raise LoadError(f"{file_path}: no data rows found below the header")
    return records
