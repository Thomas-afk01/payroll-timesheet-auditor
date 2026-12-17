from __future__ import annotations

import json
from datetime import time

import pytest

from timesheet_auditor.config import Config, ConfigError, load_config, parse_simple_yaml


def test_defaults_match_documented_values():
    config = Config()
    assert config.daily_overtime_hours == 8.0
    assert config.weekly_overtime_hours == 40.0
    assert config.night_start == time(22, 0)
    assert config.night_end == time(6, 0)
    assert config.max_shift_hours == 16.0
    assert config.weekend_days == frozenset({5, 6})
    assert config.daily_overtime_minutes == 480
    assert config.weekly_overtime_minutes == 2400
    assert config.max_shift_minutes == 960


def test_load_config_none_returns_defaults():
    assert load_config(None) == Config()


def test_load_json_config(tmp_path):
    path = tmp_path / "audit.json"
    path.write_text(
        json.dumps(
            {
                "daily_overtime_hours": 7.5,
                "weekly_overtime_hours": 37.5,
                "night_start": "21:00",
                "night_end": "05:30",
                "max_shift_hours": 12,
                "weekend_days": ["fri", "sat"],
            }
        ),
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.daily_overtime_hours == 7.5
    assert config.weekly_overtime_hours == 37.5
    assert config.night_start == time(21, 0)
    assert config.night_end == time(5, 30)
    assert config.max_shift_hours == 12.0
    assert config.weekend_days == frozenset({4, 5})


def test_partial_json_config_keeps_defaults(tmp_path):
    path = tmp_path / "audit.json"
    path.write_text('{"daily_overtime_hours": 6}', encoding="utf-8")
    config = load_config(path)
    assert config.daily_overtime_hours == 6.0
    assert config.weekly_overtime_hours == 40.0
    assert config.weekend_days == frozenset({5, 6})


def test_load_yaml_config_with_comments_and_inline_list(tmp_path):
    path = tmp_path / "audit.yaml"
    path.write_text(
        "# thresholds for the March payroll run\n"
        "daily_overtime_hours: 7.5   # hours before daily overtime\n"
        "weekly_overtime_hours: 38\n"
        'night_start: "22:30"\n'
        "night_end: 06:00\n"
        "max_shift_hours: 14\n"
        "weekend_days: [fri, sat]  # inline list\n",
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.daily_overtime_hours == 7.5
    assert config.weekly_overtime_hours == 38.0
    assert config.night_start == time(22, 30)
    assert config.night_end == time(6, 0)
    assert config.max_shift_hours == 14.0
    assert config.weekend_days == frozenset({4, 5})


def test_yaml_yml_suffix_and_extensionless_json(tmp_path):
    yml = tmp_path / "audit.yml"
    yml.write_text("daily_overtime_hours: 9\n", encoding="utf-8")
    assert load_config(yml).daily_overtime_hours == 9.0

    raw = tmp_path / "audit.conf"
    raw.write_text('{"weekly_overtime_hours": 35}', encoding="utf-8")
    assert load_config(raw).weekly_overtime_hours == 35.0

    raw_yaml = tmp_path / "audit.txt"
    raw_yaml.write_text("weekly_overtime_hours: 36\n", encoding="utf-8")
    assert load_config(raw_yaml).weekly_overtime_hours == 36.0


def test_empty_config_file_returns_defaults(tmp_path):
    path = tmp_path / "empty.yaml"
    path.write_text("# nothing set here\n", encoding="utf-8")
    assert load_config(path) == Config()


def test_unknown_setting_is_rejected_with_helpful_message(tmp_path):
    path = tmp_path / "audit.json"
    path.write_text('{"daily_overtime": 8}', encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        load_config(path)
    message = str(excinfo.value)
    assert "daily_overtime" in message
    assert "daily_overtime_hours" in message


def test_nested_section_is_rejected():
    with pytest.raises(ConfigError, match="nested sections"):
        Config.from_dict({"rules": {"daily_overtime_hours": 8}})


def test_missing_config_file_raises(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_invalid_json_raises(tmp_path):
    path = tmp_path / "audit.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid JSON"):
        load_config(path)


@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"daily_overtime_hours": "eight"}, "must be a number"),
        ({"daily_overtime_hours": -1}, "0 or more"),
        ({"weekly_overtime_hours": True}, "must be a number"),
        ({"max_shift_hours": 0}, "greater than 0"),
        ({"night_start": "25:00"}, "HH:MM"),
        ({"night_end": 6}, "HH:MM"),
        ({"weekend_days": "sat"}, "list of weekday names"),
        ({"weekend_days": ["funday"]}, "unknown day"),
        ({"night_start": "22:00", "typo": 1}, "unknown config setting"),
    ],
)
def test_invalid_values_raise_config_error(data, match):
    with pytest.raises(ConfigError, match=match):
        Config.from_dict(data)


def test_weekend_days_accepts_numbers_and_names_case_insensitively():
    config = Config.from_dict({"weekend_days": ["Sunday", 5, "0"]})
    assert config.weekend_days == frozenset({6, 5, 0})


def test_weekend_days_can_be_empty():
    assert Config.from_dict({"weekend_days": []}).weekend_days == frozenset()


def test_to_dict_round_trips_through_from_dict():
    config = Config.from_dict(
        {"daily_overtime_hours": 7, "night_start": "21:15", "weekend_days": ["Fri", "sat"]}
    )
    restored = Config.from_dict(config.to_dict())
    assert restored == config
    assert config.to_dict()["weekend_days"] == ["Fri", "Sat"]
    assert config.to_dict()["night_start"] == "21:15"


def test_parse_simple_yaml_reports_line_numbers():
    with pytest.raises(ConfigError, match="line 2"):
        parse_simple_yaml("daily_overtime_hours: 8\nthis is not yaml\n")
    with pytest.raises(ConfigError, match="duplicate key"):
        parse_simple_yaml("daily_overtime_hours: 8\ndaily_overtime_hours: 9\n")
    with pytest.raises(ConfigError, match="block lists"):
        parse_simple_yaml("weekend_days:\n  - sat\n  - sun\n")
    with pytest.raises(ConfigError, match="tabs"):
        parse_simple_yaml("daily_overtime_hours:\n\t8\n")


def test_yaml_hash_inside_quotes_is_not_a_comment():
    parsed = parse_simple_yaml('note: "shift # not a comment"\n')
    assert parsed["note"] == "shift # not a comment"


def test_config_is_frozen():
    from dataclasses import FrozenInstanceError

    config = Config()
    with pytest.raises(FrozenInstanceError):
        config.daily_overtime_hours = 7  # type: ignore[misc]
