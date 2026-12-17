"""Plain-text console summary of an audit run."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .models import AuditResult
from .parsing import hours_from_minutes, percent_from_minutes
from .rules import RULES, SEVERITY_ORDER, SEVERITY_RANK


def _table(
    headers: list[str],
    rows: list[list[str]],
    *,
    aligns: list[str] | None = None,
) -> list[str]:
    """Render a simple fixed-width table (no external dependencies)."""
    count = len(headers)
    aligns = aligns or ["left"] * count
    widths = [len(h) for h in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def render(cells: list[str]) -> str:
        parts = []
        for index, cell in enumerate(cells):
            if aligns[index] == "right":
                parts.append(cell.rjust(widths[index]))
            else:
                parts.append(cell.ljust(widths[index]))
        return "  ".join(parts).rstrip()

    lines = [render(headers)]
    lines.append("  ".join("-" * width for width in widths).rstrip())
    lines.extend(render(row) for row in rows)
    return lines


def format_summary(
    result: AuditResult,
    output_path: str | Path,
    *,
    max_findings: int = 8,
) -> str:
    """Build the console summary text (no trailing newline)."""
    counted = [r for r in result.results if r.counted]
    weeks = {r.week_key for r in counted if r.week_key}
    totals = result.totals
    lines: list[str] = []

    lines.append("Timesheet audit")
    lines.append(f"  Source     {result.source}")
    if result.period_start and result.period_end:
        lines.append(
            f"  Period     {result.period_start.isoformat()} to "
            f"{result.period_end.isoformat()} ({len(weeks)} ISO week"
            f"{'' if len(weeks) == 1 else 's'})"
        )
    lines.append(
        f"  Rows       {result.rows_read} read, {result.shifts_counted} counted, "
        f"{result.shifts_excluded} excluded"
    )
    lines.append(f"  Employees  {len(result.employees)}")

    lines.append("")
    lines.append("Hours (h)")
    lines.append(f"  Net                 {hours_from_minutes(totals.net_minutes):>9.2f}")
    lines.append(f"  Regular             {hours_from_minutes(totals.regular_minutes):>9.2f}")
    lines.append(f"  Daily overtime      {hours_from_minutes(totals.daily_ot_minutes):>9.2f}")
    lines.append(f"  Weekly overtime     {hours_from_minutes(totals.weekly_ot_minutes):>9.2f}")
    lines.append(f"  Total overtime      {hours_from_minutes(totals.total_ot_minutes):>9.2f}")
    lines.append(f"  Night               {hours_from_minutes(totals.night_minutes):>9.2f}")
    lines.append(f"  Weekend             {hours_from_minutes(totals.weekend_minutes):>9.2f}")
    lines.append(
        "  Overtime share      "
        f"{percent_from_minutes(totals.total_ot_minutes, totals.net_minutes) * 100:>8.1f}%"
    )

    lines.append("")
    lines.append("Employees")
    employee_rows: list[list[str]] = []
    for employee in result.employees:
        employee_rows.append(
            [
                employee.employee_id,
                employee.employee_name,
                str(employee.shifts),
                f"{hours_from_minutes(employee.net_minutes):.2f}",
                f"{hours_from_minutes(employee.total_ot_minutes):.2f}",
                f"{hours_from_minutes(employee.night_minutes):.2f}",
                str(employee.anomalies),
            ]
        )
    employee_rows.append(
        [
            "TOTAL",
            "",
            str(sum(e.shifts for e in result.employees)),
            f"{hours_from_minutes(totals.net_minutes):.2f}",
            f"{hours_from_minutes(totals.total_ot_minutes):.2f}",
            f"{hours_from_minutes(totals.night_minutes):.2f}",
            str(len(result.anomalies)),
        ]
    )
    employee_table = _table(
        ["ID", "Name", "Shifts", "Net (h)", "OT (h)", "Night (h)", "Anomalies"],
        employee_rows,
        aligns=["left", "left", "right", "right", "right", "right", "right"],
    )
    lines.extend("  " + line for line in employee_table)

    lines.append("")
    severity_counts = result.anomaly_counts_by_severity()
    lines.append(
        f"Anomalies ({len(result.anomalies)}: high {severity_counts.get('high', 0)}, "
        f"medium {severity_counts.get('medium', 0)}, low {severity_counts.get('low', 0)})"
    )
    if result.anomalies:
        rule_counts = Counter(a.rule_id for a in result.anomalies)
        rule_rows: list[list[str]] = []
        for rule_id, count in sorted(
            rule_counts.items(),
            key=lambda item: (SEVERITY_ORDER.index(RULES[item[0]][1]), item[0]),
        ):
            name, severity = RULES[rule_id]
            rule_rows.append([severity, rule_id, name, str(count)])
        lines.extend(
            "  " + line
            for line in _table(
                ["Severity", "Rule", "Name", "Count"],
                rule_rows,
                aligns=["left", "left", "left", "right"],
            )
        )

        flagged = [r for r in result.results if r.anomalies]
        flagged.sort(
            key=lambda r: (
                min(SEVERITY_RANK.get(a.severity, 9) for a in r.anomalies),
                r.shift.row_number,
            )
        )
        if flagged:
            lines.append("")
            lines.append("Top findings (by row)")
            for item in flagged[:max_findings]:
                top = sorted(
                    item.anomalies, key=lambda a: (SEVERITY_RANK.get(a.severity, 9), a.rule_id)
                )[0]
                lines.append(
                    f"  row {top.row_number!s:>4}  {top.rule_id}  {top.severity:<6}  "
                    f"{top.employee_id or '(missing)':<8}  {top.date or '(no date)':<10}  "
                    f"{_shorten(top.message, 78)}"
                )
            hidden = len(flagged) - max_findings
            if hidden > 0:
                lines.append(f"  ... and {hidden} more rows with findings in the Anomalies sheet")
    else:
        lines.append("  No anomalies detected.")

    lines.append("")
    lines.append(f"Report written to: {Path(output_path)}")
    return "\n".join(lines)


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def format_quiet(result: AuditResult, output_path: str | Path) -> str:
    """One-line summary for scripts and CI logs."""
    return (
        f"Report: {Path(output_path)!s} | counted: {result.shifts_counted} | "
        f"excluded: {result.shifts_excluded} | anomalies: {len(result.anomalies)}"
    )
