"""Plain data containers passed between the loader, the rules engine and the report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time


@dataclass(frozen=True)
class RawRow:
    """One source row exactly as read, before any interpretation."""

    row_number: int
    employee_id: str
    employee_name: str
    date: str
    clock_in: str
    clock_out: str
    break_minutes: str


@dataclass
class Shift:
    """A source row after parsing. Times/dates are ``None`` when unparseable."""

    row_number: int
    employee_id: str
    employee_name: str
    date: date | None
    clock_in: time | None
    clock_out: time | None
    break_minutes: int
    raw: RawRow


@dataclass(frozen=True)
class Anomaly:
    rule_id: str
    rule_name: str
    severity: str
    row_number: int | None
    employee_id: str
    employee_name: str
    date: str
    message: str


@dataclass
class ShiftResult:
    """Evaluation of one row: its anomalies and its contribution to totals."""

    shift: Shift
    anomalies: list[Anomaly] = field(default_factory=list)
    counted: bool = False
    duration_minutes: int = 0
    net_minutes: int = 0
    counted_minutes: int = 0
    regular_minutes: int = 0
    daily_ot_minutes: int = 0
    weekly_ot_minutes: int = 0
    night_minutes: int = 0
    weekend: bool = False
    week_key: tuple[int, int] | None = None
    paid_segments: list[tuple[int, int]] = field(default_factory=list)

    @property
    def date_iso(self) -> str:
        if self.shift.date is not None:
            return self.shift.date.isoformat()
        return self.shift.raw.date.strip()

    @property
    def status(self) -> str:
        if not self.counted:
            return "excluded"
        if any(a.rule_id != RULE_WEEKEND_WORK for a in self.anomalies):
            return "flagged"
        return "ok"


RULE_WEEKEND_WORK = "E009"


@dataclass
class Totals:
    net_minutes: int = 0
    regular_minutes: int = 0
    daily_ot_minutes: int = 0
    weekly_ot_minutes: int = 0
    night_minutes: int = 0
    weekend_minutes: int = 0

    @property
    def total_ot_minutes(self) -> int:
        return self.daily_ot_minutes + self.weekly_ot_minutes


@dataclass
class EmployeeSummary:
    employee_id: str
    employee_name: str
    days_worked: int
    shifts: int
    net_minutes: int
    regular_minutes: int
    daily_ot_minutes: int
    weekly_ot_minutes: int
    night_minutes: int
    weekend_minutes: int
    anomalies: int
    high_severity_anomalies: int

    @property
    def total_ot_minutes(self) -> int:
        return self.daily_ot_minutes + self.weekly_ot_minutes


@dataclass
class AuditResult:
    source: str
    generated_at: datetime
    config: object  # Config; typed loosely to avoid an import cycle
    results: list[ShiftResult]
    anomalies: list[Anomaly]
    employees: list[EmployeeSummary]
    totals: Totals
    rows_read: int
    period_start: date | None
    period_end: date | None

    @property
    def shifts_counted(self) -> int:
        return sum(1 for r in self.results if r.counted)

    @property
    def shifts_excluded(self) -> int:
        return sum(1 for r in self.results if not r.counted)

    def anomaly_counts_by_severity(self) -> dict[str, int]:
        counts = {"high": 0, "medium": 0, "low": 0}
        for anomaly in self.anomalies:
            counts[anomaly.severity] = counts.get(anomaly.severity, 0) + 1
        return counts
