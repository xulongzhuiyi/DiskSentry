from __future__ import annotations

import pytest

from disksentry.paths import PathGuard
from disksentry.rules import RuleError, default_config_path, load_config, parse_config


def _config(root: str, **overrides):
    rule = {
        "id": "app-logs",
        "enabled": False,
        "root": root,
        "include": ["*.log"],
        "min_age_days": 30,
    }
    rule.update(overrides)
    return {"schema_version": 1, "anomaly": {}, "rules": [rule]}


def test_parse_valid_config():
    ruleset = parse_config(_config("/var/log/example-app"), guard=PathGuard())
    assert len(ruleset.rules) == 1
    rule = ruleset.rules[0]
    assert rule.id == "app-logs"
    assert rule.enabled is False
    assert rule.include == ("*.log",)
    assert len(ruleset.version_hash()) == 64
    assert ruleset.warnings


@pytest.mark.parametrize(
    "root",
    ["/www/wwwroot/site", "/www/cache/wpcache", "/", "/var", "/var/log", "/etc", "/var/lib/mysql"],
)
def test_reject_protected_or_broad_root(root):
    with pytest.raises(RuleError):
        parse_config(_config(root), guard=PathGuard())


def test_reject_duplicate_ids():
    data = _config("/var/log/example-app")
    data["rules"].append(dict(data["rules"][0]))
    with pytest.raises(RuleError):
        parse_config(data, guard=PathGuard())


def test_reject_missing_include():
    data = _config("/var/log/example-app", include=[])
    with pytest.raises(RuleError):
        parse_config(data, guard=PathGuard())


def test_reject_bad_risk():
    data = _config("/var/log/example-app", risk="extreme")
    with pytest.raises(RuleError):
        parse_config(data, guard=PathGuard())


def test_default_config_is_valid():
    ruleset = load_config(default_config_path(), PathGuard())
    assert ruleset.rules
    assert ruleset.rules[0].enabled is False
    assert ruleset.schema_version == 1


def test_load_config_file(tmp_path):
    config = tmp_path / "rules.toml"
    config.write_text(
        """
schema_version = 1

[anomaly]
disk_warn_pct = 70.0

[[rules]]
id = "tmp-logs"
enabled = false
root = "/var/log/example-app"
include = ["*.log"]
min_age_days = 10
""",
        encoding="utf-8",
    )
    ruleset = load_config(str(config), PathGuard())
    assert ruleset.anomaly["disk_warn_pct"] == 70.0
    assert ruleset.rules[0].min_age_days == 10


def test_missing_config_file():
    with pytest.raises(RuleError):
        load_config("/nonexistent/disksentry-rules.toml", PathGuard())
