"""Command-line interface for ``timesheet-audit``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .config import ConfigError, load_config
from .console import format_quiet, format_summary
from .demo import write_demo_csv
from .loader import LoadError, load_timesheet
from .report import write_report
from .rules import audit_rows

DEFAULT_OUTPUT = "audit_report.xlsx"

EPILOG = """\
examples:
  timesheet-audit timesheets.csv
  timesheet-audit timesheets.xlsx -o reports/march.xlsx --config config.yaml
  timesheet-audit timesheets.csv --fail-on-anomalies   # exit 1 if anything is flagged
  timesheet-audit --generate-demo examples/demo_timesheets.csv

exit codes:
  0  audit completed (anomalies may still be present unless --fail-on-anomalies)
  1  audit completed and at least one anomaly was found (--fail-on-anomalies only)
  2  input, configuration or output error
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="timesheet-audit",
        description=(
            "Audit employee timesheets for net hours, daily/weekly overtime, night hours, "
            "weekend work and data anomalies, then write an Excel report."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "input",
        nargs="?",
        metavar="INPUT",
        help="timesheet file to audit (.csv or .xlsx)",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        default=DEFAULT_OUTPUT,
        help=f"path of the Excel report to write (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "-c",
        "--config",
        metavar="PATH",
        help="JSON or YAML file overriding thresholds (daily/weekly overtime, night window, "
        "max shift length, weekend days)",
    )
    parser.add_argument(
        "--fail-on-anomalies",
        action="store_true",
        help="exit with status 1 when at least one anomaly is found (useful in CI)",
    )
    parser.add_argument(
        "--generate-demo",
        metavar="PATH",
        help="write the deterministic synthetic demo timesheet CSV to PATH; exits immediately "
        "unless INPUT is also provided",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="print a single summary line instead of the full console report",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.generate_demo:
        demo_path = Path(args.generate_demo)
        try:
            row_count = write_demo_csv(demo_path)
        except OSError as exc:
            print(f"error: cannot write demo file {demo_path}: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote synthetic demo timesheet with {row_count} rows to {demo_path}")
        if not args.input:
            print(f"Run: timesheet-audit {demo_path}")
            return 0

    if not args.input:
        parser.error("the input timesheet path is required (or use --generate-demo PATH)")

    try:
        rows = load_timesheet(args.input)
    except LoadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = audit_rows(rows, config, source=str(args.input))

    output = Path(args.output)
    try:
        written = write_report(result, output)
    except OSError as exc:
        print(f"error: cannot write report to {output}: {exc}", file=sys.stderr)
        return 2

    if args.quiet:
        print(format_quiet(result, written))
    else:
        print(format_summary(result, written))

    if args.fail_on_anomalies and result.anomalies:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
