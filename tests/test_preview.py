from __future__ import annotations

import os

import disksentry.preview as preview_module
from disksentry.paths import PathGuard
from disksentry.preview import build_plan, plan_summary
from disksentry.rules import parse_config


def _ruleset(root):
    return parse_config(
        {
            "schema_version": 1,
            "anomaly": {},
            "rules": [
                {
                    "id": "logs",
                    "enabled": False,
                    "root": str(root),
                    "include": ["*.log"],
                    "min_age_days": 30,
                    "keep_newest": 0,
                    "max_files": 10,
                }
            ],
        },
        guard=PathGuard(),
    )


def test_build_plan_dry_run(storage, logs_tree):
    logs, now = logs_tree
    ruleset = _ruleset(logs)
    before = {path.name: os.stat(path).st_mtime_ns for path in logs.rglob("*") if path.is_file()}
    plan, results = build_plan(ruleset, ["logs"], PathGuard(), storage, now=now)
    after = {path.name: os.stat(path).st_mtime_ns for path in logs.rglob("*") if path.is_file()}

    assert plan.plan_id.startswith("plan-")
    assert plan.status == "pending_approval"
    assert plan.file_count == 3
    assert plan.total_bytes == 800
    assert plan.risk == "low"
    assert plan.rules == ["logs"]
    assert plan.items
    assert any("执行器" in item for item in plan.verification)
    assert before == after

    stored = storage.get_plan(plan.plan_id)
    assert stored
    assert stored["file_count"] == 3
    assert len(stored["items"]) == 3
    assert stored["status"] == "pending_approval"
    assert "Dry-run" in stored["note"]
    assert results[0].rule.id == "logs"


def test_plan_summary_flags_read_only(storage, logs_tree):
    logs, now = logs_tree
    plan, _ = build_plan(_ruleset(logs), ["logs"], PathGuard(), storage, now=now)
    summary = plan_summary(plan)
    assert summary["dry_run"] is True
    assert summary["plan_id"] == plan.plan_id
    assert summary["status"] == "pending_approval"


def test_no_execute_api():
    for name in ("execute", "delete", "remove", "unlink", "rmtree"):
        assert not hasattr(preview_module, name)
