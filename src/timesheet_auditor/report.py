"""Excel workbook report: Summary, Daily Detail, Anomalies and Employees."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from . import __version__
from .models import AuditResult
from .parsing import hours_from_minutes, percent_from_minutes
from .rules import RULES, SEVERITY_ORDER

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
TITLE_FONT = Font(bold=True, size=16, color="1F3864")
SUBTITLE_FONT = Font(italic=True, size=10, color="595959")
SECTION_FONT = Font(bold=True, size=12, color="1F3864")
TOTAL_FONT = Font(bold=True, color="1F3864")
TOTAL_FILL = PatternFill("solid", fgColor="E9EDF4")
NOTE_FONT = Font(italic=True, color="595959")
THIN_SIDE = Side(style="thin", color="D9D9D9")
BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)

SEVERITY_FILLS = {
    "high": PatternFill("solid", fgColor="FFC7CE"),
    "medium": PatternFill("solid", fgColor="FFEB9C"),
    "low": PatternFill("solid", fgColor="DDEBF7"),
}
SEVERITY_FONTS = {
    "high": Font(bold=True, color="9C0006"),
    "medium": Font(color="7F6000"),
    "low": Font(color="1F3864"),
}
STATUS_FILLS = {
    "excluded": PatternFill("solid", fgColor="F2F2F2"),
    "flagged": PatternFill("solid", fgColor="FFF2CC"),
}
HOUR_FORMAT = "0.00"

DAILY_HEADERS = [
    "Date",
    "Weekday",
    "ISO Week",
    "Employee ID",
    "Employee Name",
    "Clock In",
    "Clock Out",
    "Break (min)",
    "Duration (h)",
    "Net (h)",
    "Counted (h)",
    "Regular (h)",
    "Daily OT (h)",
    "Weekly OT (h)",
    "Night (h)",
    "Weekend",
    "Status",
    "Anomalies",
]

ANOMALY_HEADERS = [
    "Rule ID",
    "Rule",
    "Severity",
    "Row",
    "Employee ID",
    "Employee Name",
    "Date",
    "Message",
]

EMPLOYEE_HEADERS = [
    "Employee ID",
    "Employee Name",
    "Days Worked",
    "Shifts",
    "Net (h)",
    "Regular (h)",
    "Daily OT (h)",
    "Weekly OT (h)",
    "Total OT (h)",
    "Night (h)",
    "Weekend (h)",
    "OT Share",
    "Anomalies",
    "High-Severity Anomalies",
]


# --------------------------------------------------------------------------- #
# styling helpers
# --------------------------------------------------------------------------- #
def _write_headers(ws: Worksheet, row: int, headers: list[str]) -> None:
    for column, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=column, value=header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = BORDER
    ws.row_dimensions[row].height = 20


def _section_title(ws: Worksheet, row: int, text: str) -> int:
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = SECTION_FONT
    return row + 1


def _autosize(
    ws: Worksheet,
    *,
    min_width: int = 10,
    max_width: int = 60,
    skip_rows: tuple[int, ...] = (),
) -> None:
    for column_index in range(1, ws.max_column + 1):
        longest = 0
        for row_index in range(1, ws.max_row + 1):
            if row_index in skip_rows:
                continue
            value = ws.cell(row=row_index, column=column_index).value
            if value is None:
                continue
            for line in str(value).splitlines():
                longest = max(longest, len(line))
        ws.column_dimensions[get_column_letter(column_index)].width = max(
            min_width, min(max_width, longest + 2)
        )


def _style_total_row(ws: Worksheet, row: int, columns: int) -> None:
    for column in range(1, columns + 1):
        cell = ws.cell(row=row, column=column)
        cell.font = TOTAL_FONT
        cell.fill = TOTAL_FILL
        cell.border = BORDER


def _page_setup(
    ws: Worksheet, *, orientation: str = "landscape", repeat_header: bool = False
) -> None:
    """Print-friendly page setup: one page wide, header row repeated."""
    ws.page_setup.orientation = orientation
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_options.horizontalCentered = False
    if repeat_header:
        ws.print_title_rows = "1:1"
    ws.page_margins.left = 0.4
    ws.page_margins.right = 0.4
    ws.page_margins.top = 0.5
    ws.page_margins.bottom = 0.5


# --------------------------------------------------------------------------- #
# sheets
# --------------------------------------------------------------------------- #
def _build_summary(ws: Worksheet, result: AuditResult) -> None:
    ws.sheet_view.showGridLines = False
    ws["A1"] = "Payroll Timesheet Audit Report"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:D1")
    ws["A2"] = (
        f"Source: {result.source}  |  Generated: "
        f"{result.generated_at.strftime('%Y-%m-%d %H:%M:%S')} UTC  |  v{__version__}"
    )
    ws["A2"].font = SUBTITLE_FONT
    ws.merge_cells("A2:D2")
    ws.row_dimensions[1].height = 24

    severity_counts = result.anomaly_counts_by_severity()
    totals = result.totals
    overview: list[tuple[str, object, str | None]] = [
        ("Source file", result.source, None),
        ("Rows read", result.rows_read, None),
        ("Shifts counted", result.shifts_counted, None),
        ("Shifts excluded", result.shifts_excluded, None),
        ("Employees", len(result.employees), None),
        ("Period start", result.period_start.isoformat() if result.period_start else "n/a", None),
        ("Period end", result.period_end.isoformat() if result.period_end else "n/a", None),
        ("Total net hours", hours_from_minutes(totals.net_minutes), HOUR_FORMAT),
        ("Regular hours", hours_from_minutes(totals.regular_minutes), HOUR_FORMAT),
        ("Daily overtime hours", hours_from_minutes(totals.daily_ot_minutes), HOUR_FORMAT),
        ("Weekly overtime hours", hours_from_minutes(totals.weekly_ot_minutes), HOUR_FORMAT),
        ("Total overtime hours", hours_from_minutes(totals.total_ot_minutes), HOUR_FORMAT),
        ("Night hours (night window)", hours_from_minutes(totals.night_minutes), HOUR_FORMAT),
        ("Weekend hours", hours_from_minutes(totals.weekend_minutes), HOUR_FORMAT),
        ("Anomalies (high)", severity_counts.get("high", 0), None),
        ("Anomalies (medium)", severity_counts.get("medium", 0), None),
        ("Anomalies (low)", severity_counts.get("low", 0), None),
        ("Anomalies (total)", len(result.anomalies), None),
    ]

    row = 4
    row = _section_title(ws, row, "Audit overview")
    _write_headers(ws, row, ["Metric", "Value"])
    row += 1
    for label, value, number_format in overview:
        label_cell = ws.cell(row=row, column=1, value=label)
        value_cell = ws.cell(row=row, column=2, value=value)
        if number_format:
            value_cell.number_format = number_format
        label_cell.border = BORDER
        value_cell.border = BORDER
        row += 1

    row += 1
    row = _section_title(ws, row, "Anomalies by rule")
    _write_headers(ws, row, ["Rule ID", "Rule", "Severity", "Count"])
    row += 1
    rule_counts = Counter(a.rule_id for a in result.anomalies)
    if not rule_counts:
        note = ws.cell(row=row, column=1, value="No anomalies detected in this timesheet.")
        note.font = NOTE_FONT
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
        row += 1
    else:
        ordered = sorted(
            rule_counts.items(),
            key=lambda item: (SEVERITY_ORDER.index(RULES[item[0]][1]), item[0]),
        )
        for rule_id, count in ordered:
            name, severity = RULES[rule_id]
            ws.cell(row=row, column=1, value=rule_id).border = BORDER
            ws.cell(row=row, column=2, value=name).border = BORDER
            severity_cell = ws.cell(row=row, column=3, value=severity)
            severity_cell.fill = SEVERITY_FILLS[severity]
            severity_cell.font = SEVERITY_FONTS[severity]
            severity_cell.border = BORDER
            ws.cell(row=row, column=4, value=count).border = BORDER
            row += 1

    row += 1
    row = _section_title(ws, row, "Applied configuration")
    _write_headers(ws, row, ["Setting", "Value"])
    row += 1
    for key, value in result.config.to_dict().items():  # type: ignore[attr-defined]
        display = ", ".join(value) if isinstance(value, list) else str(value)
        ws.cell(row=row, column=1, value=key).border = BORDER
        value_cell = ws.cell(row=row, column=2, value=display)
        value_cell.alignment = Alignment(horizontal="left")
        value_cell.border = BORDER
        row += 1

    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 36
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 10
    ws.freeze_panes = "A4"
    _page_setup(ws, orientation="portrait")


def _build_daily_detail(ws: Worksheet, result: AuditResult) -> None:
    _write_headers(ws, 1, DAILY_HEADERS)
    row = 2
    for item in result.results:
        shift = item.shift
        anomaly_ids = ", ".join(sorted({a.rule_id for a in item.anomalies}))
        values: list[object] = [
            item.date_iso,
            shift.date.strftime("%a") if shift.date else "",
            f"{item.week_key[0]}-W{item.week_key[1]:02d}" if item.week_key else "",
            shift.employee_id,
            shift.employee_name,
            shift.clock_in.strftime("%H:%M") if shift.clock_in else shift.raw.clock_in.strip(),
            shift.clock_out.strftime("%H:%M") if shift.clock_out else shift.raw.clock_out.strip(),
            shift.break_minutes,
            hours_from_minutes(item.duration_minutes),
            hours_from_minutes(item.net_minutes),
            hours_from_minutes(item.counted_minutes),
            hours_from_minutes(item.regular_minutes),
            hours_from_minutes(item.daily_ot_minutes),
            hours_from_minutes(item.weekly_ot_minutes),
            hours_from_minutes(item.night_minutes),
            "yes" if item.weekend else "no",
            item.status if item.counted else "excluded",
            anomaly_ids,
        ]
        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=column, value=value)
            cell.border = BORDER
            if column >= 9 and column <= 15:
                cell.number_format = HOUR_FORMAT
                cell.alignment = Alignment(horizontal="right")
        status_cell = ws.cell(row=row, column=DAILY_HEADERS.index("Status") + 1)
        fill = STATUS_FILLS.get(str(status_cell.value))
        if fill is not None:
            status_cell.fill = fill
        row += 1

    last_data_row = row - 1
    totals = result.totals
    totals_values: list[object] = [
        "TOTAL",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        hours_from_minutes(sum(r.duration_minutes for r in result.results if r.counted)),
        hours_from_minutes(sum(r.net_minutes for r in result.results if r.counted)),
        hours_from_minutes(totals.net_minutes),
        hours_from_minutes(totals.regular_minutes),
        hours_from_minutes(totals.daily_ot_minutes),
        hours_from_minutes(totals.weekly_ot_minutes),
        hours_from_minutes(totals.night_minutes),
        "",
        "",
        "",
    ]
    for column, value in enumerate(totals_values, start=1):
        cell = ws.cell(row=row, column=column, value=value)
        if isinstance(value, float):
            cell.number_format = HOUR_FORMAT
    _style_total_row(ws, row, len(DAILY_HEADERS))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(DAILY_HEADERS))}{last_data_row}"
    _autosize(ws, min_width=10, max_width=26)
    _page_setup(ws, repeat_header=True)


def _build_anomalies(ws: Worksheet, result: AuditResult) -> None:
    _write_headers(ws, 1, ANOMALY_HEADERS)
    row = 2
    if not result.anomalies:
        note = ws.cell(row=row, column=1, value="No anomalies detected in this timesheet.")
        note.font = NOTE_FONT
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(ANOMALY_HEADERS))
    for anomaly in result.anomalies:
        values: list[object] = [
            anomaly.rule_id,
            anomaly.rule_name,
            anomaly.severity,
            anomaly.row_number,
            anomaly.employee_id,
            anomaly.employee_name,
            anomaly.date,
            anomaly.message,
        ]
        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=column, value=value)
            cell.border = BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=(column == 8))
        severity_cell = ws.cell(row=row, column=3)
        severity_cell.fill = SEVERITY_FILLS[anomaly.severity]
        severity_cell.font = SEVERITY_FONTS[anomaly.severity]
        if len(anomaly.message) > 68:
            # Wrapped text does not auto-fit in every spreadsheet viewer.
            lines = (len(anomaly.message) // 66) + 1
            ws.row_dimensions[row].height = 15 * min(lines, 4)
        row += 1

    ws.freeze_panes = "A2"
    if result.anomalies:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(ANOMALY_HEADERS))}{row - 1}"
    _autosize(ws, min_width=8, max_width=70)
    ws.column_dimensions["H"].width = 70
    _page_setup(ws, repeat_header=True)


def _build_employees(ws: Worksheet, result: AuditResult) -> None:
    _write_headers(ws, 1, EMPLOYEE_HEADERS)
    row = 2
    for employee in result.employees:
        values: list[object] = [
            employee.employee_id,
            employee.employee_name,
            employee.days_worked,
            employee.shifts,
            hours_from_minutes(employee.net_minutes),
            hours_from_minutes(employee.regular_minutes),
            hours_from_minutes(employee.daily_ot_minutes),
            hours_from_minutes(employee.weekly_ot_minutes),
            hours_from_minutes(employee.total_ot_minutes),
            hours_from_minutes(employee.night_minutes),
            hours_from_minutes(employee.weekend_minutes),
            percent_from_minutes(employee.total_ot_minutes, employee.net_minutes),
            employee.anomalies,
            employee.high_severity_anomalies,
        ]
        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=column, value=value)
            cell.border = BORDER
            if 5 <= column <= 11:
                cell.number_format = HOUR_FORMAT
            if column == 12:
                cell.number_format = "0.0%"
        row += 1

    totals = result.totals
    totals_values: list[object] = [
        "TOTAL",
        "",
        sum(e.days_worked for e in result.employees),
        sum(e.shifts for e in result.employees),
        hours_from_minutes(totals.net_minutes),
        hours_from_minutes(totals.regular_minutes),
        hours_from_minutes(totals.daily_ot_minutes),
        hours_from_minutes(totals.weekly_ot_minutes),
        hours_from_minutes(totals.total_ot_minutes),
        hours_from_minutes(totals.night_minutes),
        hours_from_minutes(totals.weekend_minutes),
        percent_from_minutes(totals.total_ot_minutes, totals.net_minutes),
        len(result.anomalies),
        sum(e.high_severity_anomalies for e in result.employees),
    ]
    for column, value in enumerate(totals_values, start=1):
        cell = ws.cell(row=row, column=column, value=value)
        if 5 <= column <= 11 and isinstance(value, float):
            cell.number_format = HOUR_FORMAT
        if column == 12:
            cell.number_format = "0.0%"
    _style_total_row(ws, row, len(EMPLOYEE_HEADERS))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(EMPLOYEE_HEADERS))}{row - 1}"
    _autosize(ws, min_width=9, max_width=30)
    _page_setup(ws, repeat_header=True)


# --------------------------------------------------------------------------- #
# public API
# --------------------------------------------------------------------------- #
def build_workbook(result: AuditResult) -> Workbook:
    """Build the four-sheet report workbook in memory."""
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    _build_summary(summary, result)
    _build_daily_detail(workbook.create_sheet("Daily Detail"), result)
    _build_anomalies(workbook.create_sheet("Anomalies"), result)
    _build_employees(workbook.create_sheet("Employees"), result)

    naive = result.generated_at.replace(tzinfo=None)
    workbook.properties.title = "Payroll Timesheet Audit Report"
    workbook.properties.subject = f"Timesheet audit of {result.source}"
    workbook.properties.creator = "payroll-timesheet-auditor"
    workbook.properties.created = naive
    workbook.properties.modified = naive
    return workbook


def write_report(result: AuditResult, path: str | Path) -> Path:
    """Write the report workbook to ``path``, creating parent directories."""
    destination = Path(path)
    if destination.parent and not destination.parent.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
    build_workbook(result).save(destination)
    return destination
