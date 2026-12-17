"""Audit thresholds: defaults, JSON loading, and a small YAML subset parser.

The package deliberately depends on ``openpyxl`` only, so YAML support is a
self-contained parser for the subset a config file needs: nested mappings,
scalars, inline lists and ``#`` comments.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Any

from .parsing import parse_time


class ConfigError(ValueError):
    """Raised when a config file is unreadable or contains invalid settings."""


DAY_NAMES: dict[str, int] = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}

SETTING_KEYS = (
    "daily_overtime_hours",
    "weekly_overtime_hours",
    "night_start",
    "night_end",
    "max_shift_hours",
    "weekend_days",
)

DEFAULT_WEEKEND_DAYS = frozenset({5, 6})


@dataclass(frozen=True)
class Config:
    """Configurable audit thresholds."""

    daily_overtime_hours: float = 8.0
    weekly_overtime_hours: float = 40.0
    night_start: time = field(default_factory=lambda: time(22, 0))
    night_end: time = field(default_factory=lambda: time(6, 0))
    max_shift_hours: float = 16.0
    weekend_days: frozenset[int] = field(default_factory=lambda: DEFAULT_WEEKEND_DAYS)

    @property
    def daily_overtime_minutes(self) -> int:
        return round(self.daily_overtime_hours * 60)

    @property
    def weekly_overtime_minutes(self) -> int:
        return round(self.weekly_overtime_hours * 60)

    @property
    def max_shift_minutes(self) -> int:
        return round(self.max_shift_hours * 60)

    def to_dict(self) -> dict[str, Any]:
        """Serialisable view of the effective configuration."""
        names = {v: k for k, v in DAY_NAMES.items() if len(k) == 3}
        return {
            "daily_overtime_hours": self.daily_overtime_hours,
            "weekly_overtime_hours": self.weekly_overtime_hours,
            "night_start": self.night_start.strftime("%H:%M"),
            "night_end": self.night_end.strftime("%H:%M"),
            "max_shift_hours": self.max_shift_hours,
            "weekend_days": [names[d].capitalize() for d in sorted(self.weekend_days)],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        if not isinstance(data, dict):
            raise ConfigError("config must be a mapping of setting names to values")
        nested = sorted(k for k, v in data.items() if isinstance(v, dict))
        if nested:
            raise ConfigError(
                "nested sections are not supported; put settings at the top level "
                f"(found section(s): {', '.join(nested)})"
            )
        unknown = sorted(k for k in data if k not in SETTING_KEYS)
        if unknown:
            raise ConfigError(
                "unknown config setting(s): "
                + ", ".join(unknown)
                + "; valid settings are: "
                + ", ".join(SETTING_KEYS)
            )

        def number(key: str, default: float, *, allow_zero: bool = True) -> float:
            value = data.get(key, default)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ConfigError(f"{key} must be a number, got {value!r}")
            value = float(value)
            if value < 0 or (value == 0 and not allow_zero):
                bound = "greater than 0" if not allow_zero else "0 or more"
                raise ConfigError(f"{key} must be {bound}, got {value!r}")
            return value

        def clock(key: str, default: time) -> time:
            value = data.get(key, default.strftime("%H:%M"))
            if isinstance(value, time):
                return value
            if not isinstance(value, str):
                raise ConfigError(f"{key} must be an HH:MM string, got {value!r}")
            parsed = parse_time(value)
            if parsed is None:
                raise ConfigError(f"{key} must be an HH:MM time, got {value!r}")
            return parsed

        def days(key: str, default: frozenset[int]) -> frozenset[int]:
            value = data.get(key)
            if value is None:
                return default
            if isinstance(value, str) or not isinstance(value, (list, tuple, set, frozenset)):
                raise ConfigError(f"{key} must be a list of weekday names, got {value!r}")
            result: set[int] = set()
            for item in value:
                if isinstance(item, bool):
                    raise ConfigError(f"{key} contains an invalid day: {item!r}")
                if isinstance(item, int) and 0 <= item <= 6:
                    result.add(item)
                    continue
                name = str(item).strip().lower()
                if name.isdigit() and 0 <= int(name) <= 6:
                    result.add(int(name))
                    continue
                if name not in DAY_NAMES:
                    raise ConfigError(f"{key} contains an unknown day: {item!r}")
                result.add(DAY_NAMES[name])
            return frozenset(result)

        return cls(
            daily_overtime_hours=number("daily_overtime_hours", 8.0),
            weekly_overtime_hours=number("weekly_overtime_hours", 40.0),
            night_start=clock("night_start", time(22, 0)),
            night_end=clock("night_end", time(6, 0)),
            max_shift_hours=number("max_shift_hours", 16.0, allow_zero=False),
            weekend_days=days("weekend_days", DEFAULT_WEEKEND_DAYS),
        )


def _strip_comment(line: str) -> str:
    """Remove a trailing ``#`` comment that is not inside quotes."""
    quote: str | None = None
    for index, char in enumerate(line):
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
            continue
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def _split_flow_items(text: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for char in text:
        if quote is not None:
            current.append(char)
            if char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
            current.append(char)
            continue
        if char == ",":
            items.append("".join(current))
            current = []
            continue
        current.append(char)
    tail = "".join(current)
    if tail.strip():
        items.append(tail)
    return [item.strip() for item in items if item.strip()]


_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def _parse_scalar(text: str, lineno: int) -> Any:
    value = text.strip()
    if value == "":
        return ""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    if value.startswith("[") and value.endswith("]"):
        return [_parse_scalar(item, lineno) for item in _split_flow_items(value[1:-1])]
    lowered = value.lower()
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if lowered in ("null", "none", "~"):
        return None
    if _NUMBER.match(value):
        return float(value) if ("." in value or "e" in lowered) else int(value)
    return value


def parse_simple_yaml(text: str) -> dict[str, Any]:
    """Parse the YAML subset used by config files.

    Supported: nested mappings (by indentation), scalars, inline lists
    (``[a, b]``) and comments. Block lists, anchors, multi-line strings and
    multiple documents raise :class:`ConfigError` instead of being guessed at.
    """
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw_line).rstrip()
        if not line.strip():
            continue
        stripped = line.lstrip(" ")
        if stripped.startswith("\t") or "\t" in line[: len(line) - len(stripped)]:
            raise ConfigError(f"line {lineno}: tabs are not valid YAML indentation")
        indent = len(line) - len(stripped)
        if stripped in ("---", "..."):
            continue
        if stripped.startswith("- ") or stripped == "-":
            raise ConfigError(
                f"line {lineno}: block lists are not supported; use an inline list like [sat, sun]"
            )
        if ":" not in stripped:
            raise ConfigError(f"line {lineno}: expected 'key: value'")
        key, _, value = stripped.partition(":")
        key = key.strip().strip("'\"")
        if not key:
            raise ConfigError(f"line {lineno}: empty key")
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        if indent <= stack[-1][0]:
            raise ConfigError(f"line {lineno}: unexpected indentation")
        parent = stack[-1][1]
        if key in parent:
            raise ConfigError(f"line {lineno}: duplicate key {key!r}")
        value = value.strip()
        if value == "":
            child: dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _parse_scalar(value, lineno)

    return root


def load_config(path: str | Path | None) -> Config:
    """Load a config from a JSON or YAML file; ``None`` returns defaults."""
    if path is None:
        return Config()
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigError(f"config file not found: {file_path}")
    try:
        text = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read config file {file_path}: {exc}") from exc

    suffix = file_path.suffix.lower()
    if suffix == ".json":
        data = _load_json(text, file_path)
    elif suffix in (".yaml", ".yml"):
        try:
            data = parse_simple_yaml(text)
        except ConfigError as exc:
            raise ConfigError(f"{file_path}: {exc}") from exc
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            try:
                data = parse_simple_yaml(text)
            except ConfigError as exc:
                raise ConfigError(
                    f"{file_path}: not valid JSON or supported YAML ({exc})"
                ) from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{file_path}: config must be a mapping of setting names to values")
    return Config.from_dict(data)


def _load_json(text: str, file_path: Path) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{file_path}: invalid JSON: {exc}") from exc
