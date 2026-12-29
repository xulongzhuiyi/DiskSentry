from __future__ import annotations

import os
import time

import pytest

from core.models import CleanupPlan, HandlingPolicy, ScanSchedule, Server, ThresholdSetting
from core.services.plans import create_plan
from core.services.scanning import run_scan


def _write_rules(path, root):
    path.write_text(
        f"""
schema_version = 1

[anomaly]
disk_warn_pct = 0
disk_critical_pct = 101

[[rules]]
id = "old-logs"
enabled = true
description = "test"
root = "{root}"
include = ["*.log"]
exclude = []
min_age_days = 30
min_size_bytes = 0
max_size_bytes = 0
keep_newest = 0
max_files = 100
group_by = "none"
risk = "low"
frequency = "manual"
""",
        encoding="utf-8",
    )


@pytest.fixture
def planned_server(settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    root = tmp_path / "tree"
    root.mkdir()
    old = root / "old.log"
    old.write_text("x" * 2048)
    old_time = time.time() - 90 * 86400
    os.utime(old, (old_time, old_time))
    rules = tmp_path / "rules.toml"
    _write_rules(rules, root)
    settings.DISKSENTRY_RULES_PATH = rules

    server = Server.objects.create(name="plan-local", is_local=True)
    ScanSchedule.objects.create(server=server, roots=[str(root)], depth=5, time_budget=10)
    ThresholdSetting.objects.create(
        server=server,
        disk_warn_pct=0,
        disk_critical_pct=101,
        dir_growth_min_bytes=1,
        dir_growth_pct=0,
        new_dir_min_bytes=1,
        log_growth_min_bytes=1,
    )
    return server


@pytest.mark.django_db
def test_manual_plan_has_candidate(planned_server):
    plan = create_plan(planned_server, trigger=CleanupPlan.Trigger.MANUAL)
    assert plan.status == CleanupPlan.Status.PENDING
    assert plan.file_count == 1
    assert plan.total_bytes == 2048
    assert plan.items[0]["path"].endswith("old.log")
    assert plan.verification


@pytest.mark.django_db
def test_auto_plan_runs_after_scan(planned_server):
    HandlingPolicy.objects.create(server=planned_server, mode=HandlingPolicy.Mode.AUTO_PLAN)
    job = run_scan(planned_server)
    assert job.snapshot is not None
    plan = CleanupPlan.objects.get(server=planned_server)
    assert plan.trigger == CleanupPlan.Trigger.AUTO
    assert plan.snapshot_id == job.snapshot_id
    assert plan.file_count == 1


@pytest.mark.django_db
def test_plan_without_enabled_rules_is_empty(planned_server, settings, tmp_path):
    rules = tmp_path / "disabled.toml"
    rules.write_text("schema_version = 1\n[rules]\n".replace("[rules]\n", ""), encoding="utf-8")
    settings.DISKSENTRY_RULES_PATH = rules
    plan = create_plan(planned_server)
    assert plan.status == CleanupPlan.Status.EMPTY
    assert plan.file_count == 0
    assert "没有启用的清理规则" in plan.note


@pytest.mark.django_db
def test_plan_with_missing_root_explains_empty_result(planned_server, settings, tmp_path):
    missing_root = tmp_path / "does-not-exist"
    rules = tmp_path / "missing-root.toml"
    rules.write_text(
        f"""
schema_version = 1

[[rules]]
id = "missing-rule"
enabled = false
root = "{missing_root}"
include = ["*.log"]
min_age_days = 30
keep_newest = 0
group_by = "none"
""",
        encoding="utf-8",
    )
    settings.DISKSENTRY_RULES_PATH = rules
    plan = create_plan(planned_server, rule_ids=["missing-rule"])
    assert plan.status == CleanupPlan.Status.EMPTY
    assert "根目录不存在" in plan.note
    assert str(missing_root) in plan.note
