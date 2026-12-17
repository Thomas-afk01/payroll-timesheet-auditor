# payroll-timesheet-auditor

**Audit employee timesheets, find overtime and payroll anomalies, and hand the payroll team a review-ready Excel workbook — from a single command.**

[![CI](https://github.com/Thomas-afk01/payroll-timesheet-auditor/actions/workflows/ci.yml/badge.svg)](https://github.com/Thomas-afk01/payroll-timesheet-auditor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](https://www.python.org/)

---

## The problem for a payroll team

Every pay period, timesheets arrive as CSV exports and Excel files from different sites. Before payroll can run, someone has to answer questions like:

- How many hours did each person actually work, after unpaid breaks?
- Who crossed the 8-hour daily or 40-hour weekly overtime threshold — and was any hour paid as overtime twice?
- How many night hours (22:00–06:00) and weekend hours are owed a premium?
- Which rows are unusable: a missing punch, a clock-out before the clock-in, a 18-hour "shift", the same shift entered twice, two shifts that overlap, a date like `2026-13-45`?

Doing this by hand in a spreadsheet takes hours, is hard to reproduce, and leaves no audit trail when someone asks *why* a number is what it is. `timesheet-audit` does the arithmetic in one pass, flags every suspicious row with a stable rule ID and severity, and writes an Excel report a payroll reviewer can work through — while leaving the judgement calls to a human.

It reads **CSV or XLSX**, needs only `openpyxl` at runtime, and exits non-zero on anomalies so it can gate a scheduled job.

## Features

- **CSV and XLSX input** — tolerant header detection (`Employee ID`, `clock-in`, `break`, …), multiple shifts per employee per day, blank rows skipped, native Excel dates/times normalized.
- **Correct hour math in whole minutes** — net hours = duration − break; daily overtime above 8 h; weekly overtime above 40 h **without paying the same hour twice**; night hours inside 22:00–06:00; weekend flag; every figure reconciles: `net = regular + daily OT + weekly OT`.
- **12 anomaly rules** (`E001`–`E012`) with severity, source row number and a human-readable message. Blocking problems are excluded from totals and shown as `excluded`; suspicious-but-usable rows stay in the totals and are `flagged`.
- **Excel workbook with four sheets** — `Summary`, `Daily Detail`, `Anomalies`, `Employees` — styled headers, frozen panes, filters, totals rows, and colour-coded severities.
- **Console summary** with hours, per-employee table, anomalies by rule and the top findings.
- **Configurable thresholds** via JSON or YAML: daily/weekly overtime limits, night window, maximum shift length, which weekdays count as the weekend.
- **Script-friendly** — `--fail-on-anomalies` returns exit code `1`, `--quiet` prints one line, stable exit codes `0`/`1`/`2`.
- **Deterministic demo data generator** (`--generate-demo`) so the example run below can be reproduced exactly.
- **170 pytest tests**, linted with `ruff`, CI on Python 3.11, 3.12 and 3.13.

## Quickstart

```bash
git clone https://github.com/Thomas-afk01/payroll-timesheet-auditor.git
cd payroll-timesheet-auditor
uv sync
uv run timesheet-audit examples/demo_timesheets.csv -o examples/output/audit_report.xlsx
```

Install it as a standalone tool if you prefer:

```bash
uv tool install git+https://github.com/Thomas-afk01/payroll-timesheet-auditor.git
timesheet-audit my_timesheet.xlsx -o march_report.xlsx
```

### Input format

One row per shift. Multiple rows for the same employee and day are supported (split shifts).

| Column | Required | Format | Notes |
| --- | --- | --- | --- |
| `employee_id` | yes | text | any stable identifier; empty values are flagged (`E012`) |
| `employee_name` | no | text | shown in reports; defaults to empty |
| `date` | yes | `YYYY-MM-DD` | strict; `02/03/2026`, `2026-3-2` and `2026-02-30` are flagged (`E001`) |
| `clock_in` | yes | `HH:MM` (24 h) | `H:MM` is accepted; seconds, AM/PM and out-of-range values are flagged (`E002`/`E003`) |
| `clock_out` | yes | `HH:MM` (24 h) | must be later than `clock_in` (`E005`); missing values are flagged (`E004`) |
| `break_minutes` | no | integer ≥ 0 | unpaid break in minutes; blank = 0; bad values flagged (`E010`) |

Headers are normalised before matching: case-insensitive, spaces/hyphens ignored (`Employee ID` → `employee_id`, `Clock-In` → `clock_in`), extra columns are ignored.

```csv
employee_id,employee_name,date,clock_in,clock_out,break_minutes
E-1001,Avery Chen,2026-03-02,09:00,17:30,30
E-1002,Blake Novak,2026-03-02,08:00,12:00,0
E-1002,Blake Novak,2026-03-02,13:00,17:30,0
```

> All data in `examples/` is synthetic and invented for this repository. No real employer, employee or payroll data is included.

### Configuration

Copy [`examples/audit_config.yaml`](examples/audit_config.yaml) (or the JSON version) and edit:

```yaml
daily_overtime_hours: 8.0     # daily overtime starts above this
weekly_overtime_hours: 40.0   # weekly overtime starts above this
night_start: "22:00"          # night window, may wrap past midnight
night_end: "06:00"
max_shift_hours: 16.0         # E006 above this
weekend_days: [sat, sun]      # weekday names or numbers (0 = Monday)
```

```bash
uv run timesheet-audit timesheets.xlsx --config examples/audit_config.yaml -o march_report.xlsx
```

JSON works the same way (`--config audit_config.json`). Settings omitted from the file keep their defaults; unknown keys are rejected with a message listing the valid ones, so a typo never silently falls back to a default.

## Example run

The demo is generated by the tool itself and committed at [`examples/demo_timesheets.csv`](examples/demo_timesheets.csv) (68 rows, 7 "employees", two ISO weeks in March 2026). It is designed so that one run exercises every rule:

```bash
uv run timesheet-audit examples/demo_timesheets.csv -o examples/output/audit_report.xlsx
```

```text
Timesheet audit
  Source     examples/demo_timesheets.csv
  Period     2026-03-02 to 2026-03-15 (2 ISO weeks)
  Rows       68 read, 61 counted, 7 excluded
  Employees  7

Hours (h)
  Net                    461.00
  Regular                431.50
  Daily overtime          14.50
  Weekly overtime         15.00
  Total overtime          29.50
  Night                   39.00
  Weekend                 17.00
  Overtime share           6.4%

Employees
  ID         Name               Shifts  Net (h)  OT (h)  Night (h)  Anomalies
  ---------  -----------------  ------  -------  ------  ---------  ---------
  (missing)  Unassigned (demo)       0     0.00    0.00       0.00          1
  E-1001     Avery Chen             10    82.00    2.00       0.00          0
  E-1002     Blake Novak            11    74.50    1.00       8.00          0
  E-1003     Casey Rivera           12    92.50   12.50       0.00          2
  E-1004     Devon Okafor           10    80.00    0.00       0.00          0
  E-1005     Emery Sato              7    49.50   11.50       7.00         10
  E-1006     Finley Bauer           11    82.50    2.50      24.00          2
  TOTAL                             61   461.00   29.50      39.00         15

Anomalies (15: high 8, medium 3, low 4)
  Severity  Rule  Name                          Count
  --------  ----  ----------------------------  -----
  high      E001  INVALID_DATE                      1
  high      E002  INVALID_TIME                      1
  high      E003  MISSING_CLOCK_IN                  1
  high      E004  MISSING_CLOCK_OUT                 1
  high      E005  CLOCK_OUT_NOT_AFTER_CLOCK_IN      1
  high      E006  SHIFT_EXCEEDS_MAX_HOURS           1
  high      E008  OVERLAPPING_SHIFT                 1
  high      E012  MISSING_EMPLOYEE_ID               1
  medium    E007  DUPLICATE_ROW                     1
  medium    E010  INVALID_BREAK_MINUTES             1
  medium    E011  BREAK_EXCEEDS_SHIFT               1
  low       E009  WEEKEND_WORK                      4

Top findings (by row)
  row   46  E004  high    E-1005    2026-03-03  clock_out is missing
  row   47  E005  high    E-1005    2026-03-04  clock_out (08:30) is not after clock_in (09:00); overnight shifts must be s...
  row   48  E001  high    E-1005    2026-13-45  date '2026-13-45' is not a valid YYYY-MM-DD date
  row   49  E006  high    E-1005    2026-03-06  shift lasts 17.50 h, above the 16 h limit
  row   53  E008  high    E-1005    2026-03-10  overlaps an earlier shift for E-1005 on 2026-03-10 by 0.50 h; overlapping t...
  row   54  E002  high    E-1005    2026-03-11  clock_in '25:99' is not a valid HH:MM time
  row   56  E003  high    E-1005    2026-03-13  clock_in is missing
  row   69  E012  high    (missing)  2026-03-11  employee_id is empty; the row cannot be attributed
  ... and 5 more rows with findings in the Anomalies sheet

Report written to: examples/output/audit_report.xlsx
```

### Demo run at a glance

| Metric | Value |
| --- | --- |
| Rows read | 68 |
| Shifts counted | 61 |
| Shifts excluded (blocking anomaly) | 7 |
| Employees | 7 |
| Period | 2026-03-02 → 2026-03-15 (2 ISO weeks) |
| Total net hours | 461.00 |
| Regular hours | 431.50 |
| Daily overtime hours | 14.50 |
| Weekly overtime hours | 15.00 |
| Total overtime hours | 29.50 |
| Overtime share of net hours | 6.4 % |
| Night hours | 39.00 |
| Weekend hours | 17.00 |
| Anomalies | 15 (8 high, 3 medium, 4 low) |

| Employee | Shifts | Net (h) | Total OT (h) | Night (h) | Weekend (h) | Anomalies | What the demo shows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| E-1001 Avery Chen | 10 | 82.00 | 2.00 | 0.00 | 0.00 | 0 | 40.00 h week exactly (no OT); 10 h day in week 2 = 2 h daily OT, no weekly OT |
| E-1002 Blake Novak | 11 | 74.50 | 1.00 | 8.00 | 0.00 | 0 | split shift on one day; evening and 00:00–06:00 shifts |
| E-1003 Casey Rivera | 12 | 92.50 | 12.50 | 0.00 | 12.50 | 2 | 48 h week (8 h weekly OT) and Sunday work (4.5 h) |
| E-1004 Devon Okafor | 10 | 80.00 | 0.00 | 0.00 | 0.00 | 0 | clean baseline: two 40 h weeks |
| E-1005 Emery Sato | 7 | 49.50 | 11.50 | 7.00 | 0.00 | 10 | one row for every blocking anomaly, a 17 h shift, an overlap |
| E-1006 Finley Bauer | 11 | 82.50 | 2.50 | 24.00 | 4.50 | 2 | night shifts, a non-numeric break, Saturday work |
| _(missing id)_ Unassigned (demo) | 0 | 0.00 | 0.00 | 0.00 | 0.00 | 1 | row without an `employee_id` (E012) |

The generated workbook is committed at [`examples/output/audit_report.xlsx`](examples/output/audit_report.xlsx) so you can open it without running anything. Regenerate both files deterministically whenever you like:

```bash
uv run timesheet-audit --generate-demo examples/demo_timesheets.csv
uv run timesheet-audit examples/demo_timesheets.csv -o examples/output/audit_report.xlsx
```

## How it works

```text
CSV / XLSX ──▶ loader ──▶ rules engine ──▶ AuditResult ──▶ Excel report (4 sheets)
                            │                     └────────▶ console summary
                       JSON/YAML config
```

1. **Load** (`loader.py`) — reads the first worksheet of an XLSX or the CSV rows, normalises headers, converts Excel date/time cells to text, and keeps the 1-based source row number of every record. Structural problems (missing file, missing column, no data rows) stop the run with exit code `2`.
2. **Validate each row** (`rules.py`) — dates, times and break values are parsed strictly. Blocking anomalies (unparseable or missing values, `clock_out <= clock_in`, missing `employee_id`) exclude the row from all totals; length and break anomalies keep the row but flag it.
3. **De-duplicate** — identical rows (same employee, date, clock-in, clock-out, break after normalisation) are flagged `E007`; the first occurrence is kept, later ones are excluded.
4. **Per employee and day** — shifts are ordered by start time; overlapping time is credited only once (to the earlier shift) and the later shift is flagged `E008`; paid break minutes are deducted from the end of the credited time; night minutes are the overlap of paid time with the night window; daily overtime is the excess over the daily threshold, allocated from the end of the day backwards.
5. **Per employee and ISO week** — weekly overtime is `max(0, week excess − daily overtime already paid in that week)` and is allocated from the last day of the week backwards, so weekly and daily overtime never pay the same hour twice. The week is the ISO week (Monday–Sunday).
6. **Aggregate** — totals are sums of per-shift minutes, so `net = regular + daily OT + weekly OT` holds at shift, employee and report level (asserted in the tests).

All arithmetic is done in whole minutes; hours are rounded half-up to two decimals only for display and reporting.

### The Excel workbook

| Sheet | What is in it |
| --- | --- |
| **Summary** | Report title, source, timestamp, headline metrics (rows, shifts, employees, period, hours, anomaly counts by severity), anomalies by rule, and the configuration that was applied. |
| **Daily Detail** | One row per source row in source order: date, weekday, ISO week, employee, clock-in/out, break, duration, net, counted, regular, daily OT, weekly OT, night, weekend, status (`ok` / `flagged` / `excluded`), anomaly IDs — plus a `TOTAL` row and filters. |
| **Anomalies** | One row per anomaly: rule ID, rule name, severity (colour-coded), source row, employee, date and message. |
| **Employees** | Per employee: days worked, shifts, net, regular, daily/weekly/total overtime, night, weekend, overtime share, anomaly counts — plus a `TOTAL` row. |

`counted` is what the report actually pays: it equals `net` except where overlap de-duplication reduced it. For excluded rows all hour columns are `0.00` and the status says `excluded`.

## Rules

### Time rules

| Rule | Definition |
| --- | --- |
| Net hours | `clock_out − clock_in − break_minutes` (clamped at 0) |
| Daily overtime | Hours above `daily_overtime_hours` (default 8) in one calendar day, across all that employee's shifts; allocated from the end of the day backwards |
| Weekly overtime | Hours above `weekly_overtime_hours` (default 40) in one ISO week (Mon–Sun), minus overtime already counted as daily overtime; allocated from the end of the week backwards |
| Night hours | Paid minutes inside the night window (default 22:00–06:00; the window may wrap past midnight) |
| Weekend work | Any shift whose date falls on a configured weekend day (default Saturday, Sunday) |
| Regular hours | `counted − daily overtime − weekly overtime` |

### Anomaly rules

| ID | Rule | Severity | Effect on totals | Fires when |
| --- | --- | --- | --- | --- |
| `E001` | `INVALID_DATE` | high | row excluded | `date` is not a real `YYYY-MM-DD` date |
| `E002` | `INVALID_TIME` | high | row excluded | `clock_in` or `clock_out` is neither empty nor a valid 24 h `HH:MM` time (one anomaly per bad value) |
| `E003` | `MISSING_CLOCK_IN` | high | row excluded | `clock_in` is empty |
| `E004` | `MISSING_CLOCK_OUT` | high | row excluded | `clock_out` is empty |
| `E005` | `CLOCK_OUT_NOT_AFTER_CLOCK_IN` | high | row excluded | `clock_out <= clock_in` (equal, earlier, or an overnight shift written as one row) |
| `E006` | `SHIFT_EXCEEDS_MAX_HOURS` | high | row counted, flagged | shift duration is longer than `max_shift_hours` (default 16) |
| `E007` | `DUPLICATE_ROW` | medium | later copies excluded | a row repeats an earlier employee/date/clock-in/clock-out/break combination |
| `E008` | `OVERLAPPING_SHIFT` | high | row counted for its non-overlapping part | the shift starts before an earlier shift for the same employee and day ends; the overlapping minutes are counted once |
| `E009` | `WEEKEND_WORK` | low | row counted, flagged | work on a configured weekend day (informational) |
| `E010` | `INVALID_BREAK_MINUTES` | medium | row counted with break = 0 | `break_minutes` is not a non-negative whole number |
| `E011` | `BREAK_EXCEEDS_SHIFT` | medium | row counted with 0 paid minutes | `break_minutes >=` shift duration |
| `E012` | `MISSING_EMPLOYEE_ID` | high | row excluded | `employee_id` is empty, so the row cannot be attributed |

Anomalies are sorted by severity (high → medium → low), then source row. `excluded` rows do not contribute to any hour total; `flagged` rows do.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Audit completed. Anomalies may still be present unless `--fail-on-anomalies` was given. |
| `1` | Audit completed and at least one anomaly was found, with `--fail-on-anomalies`. The report is still written. |
| `2` | Usage, input, configuration or output error (message on stderr; no report). |

```bash
# Scheduled job: fail the build when a timesheet needs review, but keep the report
uv run timesheet-audit incoming/march.xlsx -o reports/march.xlsx --fail-on-anomalies --quiet
```

## Design decisions & tradeoffs

- **Minutes, not floats.** Every duration, break and threshold is converted to whole minutes and hours are computed only for output (rounded half-up). This avoids `0.1 + 0.2` drift and makes the reconciliation invariants exact.
- **Blocking vs. flagging.** A row that cannot be evaluated (no clock-out, impossible order, bad date) is excluded instead of guessed at. A row that *can* be evaluated but looks wrong (17 h shift, invalid break) is kept in the totals and flagged, so the hours are visible and a human decides. The `status` column makes this explicit.
- **Overnight shifts are rejected, not inferred.** `22:00 → 06:00` is `E005` rather than an implicit +24 h, because silently reinterpreting an inverted pair is how a missed punch turns into a 32-hour shift. Split overnight work into two rows (or two dates) in the source.
- **Overlaps are credited once, to the earlier shift.** Double-paying overlapping time is the expensive mistake; the later shift is flagged `E008` and its `counted` column shows what survived. Both rows stay visible.
- **Breaks come off the end of credited time.** The source data does not say *when* the break was taken. Deducting it from the end is deterministic and conservative for night hours: it can never increase a night premium that a mid-shift break would have reduced differently. Totals (net, overtime) are unaffected by where the break sits.
- **Weekly overtime excludes daily overtime.** Many payroll errors come from paying a 42-hour week with one 10-hour day as *2 h daily + 2 h weekly*. Here weekly overtime is the excess beyond 40 h that is not already daily overtime, allocated to the last days of the week.
- **ISO weeks, configurable weekend.** Weeks run Monday–Sunday; weekend days are configuration (a Friday–Saturday week is one line of config). Night windows may wrap past midnight.
- **Duplicates are exact-match after normalisation.** `9:00` and `09:00`, `30` and `30.0` count as the same shift; two genuinely different shifts on the same day (a split shift) are not duplicates.
- **Strict date/time parsing.** Only `YYYY-MM-DD` and 24 h `HH:MM` are accepted (a one-digit hour is fine). `09:00:00`, `9am` and locale formats become anomalies instead of being interpreted differently per machine. Spreadsheet cells exported as real Excel dates/times are converted by the loader, so XLSX files exported from payroll systems work without editing.
- **No YAML dependency.** Runtime dependency is `openpyxl` only. YAML config is read by a small built-in parser for the subset a flat config needs (scalars, inline lists, comments); block lists, anchors and multi-line strings are rejected with a clear error instead of being guessed at. Use JSON if you need something more exotic.
- **Report timestamp is the only non-deterministic field.** Same input file, same config, same flags → identical rows, totals and anomalies; `generated_at` (UTC) is recorded in the Summary sheet and workbook metadata.
- **No rates, currencies or taxes.** The tool reports hours and their classification so a payroll system or reviewer can apply the right rates. Keeping money out of scope is what keeps the rules auditable.
- **Single-threaded, in-memory.** Designed for the size of a pay-period timesheet (thousands of rows); it deliberately avoids a database or a plugin framework.

## Tests

```bash
uv sync
uv run pytest -q      # 170 tests
uv run ruff check .   # lint
```

| Test module | Covers |
| --- | --- |
| `tests/test_parsing.py` | strict date/time parsing and rejection cases, minute/hour rounding |
| `tests/test_config.py` | defaults, JSON and YAML loading, inline lists, comments, unknown-key and invalid-value errors |
| `tests/test_loader.py` | CSV/XLSX reading, header aliases, BOM and blank rows, missing columns, corrupt workbooks, demo-file determinism |
| `tests/test_rules.py` | net hours, daily/weekly overtime allocation and no-double-count, night and weekend math, every anomaly rule, config thresholds, reconciliation invariants, the full demo dataset |
| `tests/test_report.py` | workbook sheets and headers, Summary metrics, Daily Detail values and statuses, Anomalies rows and severity colours, Employees totals, reading the file back with `openpyxl`, zero-anomaly and all-excluded edge cases |
| `tests/test_cli.py` | exit codes 0/1/2, `--fail-on-anomalies`, `--config` (JSON and YAML), `--quiet`, default output name, `--generate-demo`, `--version`, `--help`, XLSX input, unwritable output |

CI (`.github/workflows/ci.yml`) runs `ruff check .` and `pytest -q` on Python 3.11, 3.12 and 3.13 via `uv`.

### Project layout

```text
├── .github/workflows/ci.yml
├── examples/
│   ├── audit_config.json
│   ├── audit_config.yaml
│   ├── demo_timesheets.csv
│   └── output/audit_report.xlsx
├── src/timesheet_auditor/
│   ├── cli.py         # argparse CLI, exit codes
│   ├── config.py      # thresholds, JSON + YAML subset loader
│   ├── console.py     # text summary
│   ├── demo.py        # deterministic synthetic data
│   ├── loader.py      # CSV / XLSX → RawRow
│   ├── models.py      # dataclasses shared by the pipeline
│   ├── parsing.py     # strict date/time parsing, rounding
│   ├── report.py      # four-sheet Excel workbook
│   └── rules.py       # audit engine
├── tests/
├── LICENSE
├── pyproject.toml
└── README.md
```

## Roadmap

- Optional pay rates and multipliers (1.25× / 1.5× / night premium) with a cost summary sheet.
- Holiday calendars and per-employee contract rules (e.g. 7.5 h days, part-time thresholds).
- Explicit overnight-shift support (`--allow-overnight`) as an opt-in alternative to `E005`.
- Rounding policies for punch times (e.g. nearest 15 minutes, union-agreement rules).
- `--format csv|json` machine-readable output alongside the workbook, plus a `--sheet` selector for multi-tab inputs.
- Period comparison (this pay run vs. the previous one) and a PDF/HTML summary for approvers.

## License

MIT © 2026 Thomas. See [LICENSE](LICENSE).
