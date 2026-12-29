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


@pytest.mark.django_db
def test_plan_advice_explains_apt_logs(planned_server):
    from core.services.plan_advice import guide_for_item

    guide = guide_for_item({"path": "/var/log/apt/term.log.11.gz", "rule_id": "rotated-logs"})
    assert "APT" in guide["type"]
    assert guide["tone"] == "safe"


def test_plan_advice_explains_waf_logs_and_history_backups():
    from core.services.plan_advice import guide_for_item

    waf = guide_for_item(
        {"path": "/www/wwwlogs/free_waf_log/example.com_2026-08-14.log", "rule_id": "www-logs-old"}
    )
    assert "WAF" in waf["type"]
    assert waf["tone"] == "caution"

    backup = guide_for_item(
        {
            "path": "/www/wwwlogs/history_backups/example.com/example.com_access.gz",
            "rule_id": "www-logs-old",
        }
    )
    assert "历史日志备份" in backup["type"]
    assert backup["tone"] == "caution"


@pytest.mark.django_db
def test_plan_detail_shows_advice_and_review_actions(planned_server):
    from django.contrib.auth import get_user_model
    from django.test import Client
    from django.urls import reverse

    plan = create_plan(planned_server)
    user = get_user_model().objects.create_user(username="reviewer")
    client = Client(HTTP_HOST="127.0.0.1")
    client.force_login(user)
    response = client.get(reverse("core:plan_detail", args=[plan.pk]))
    assert response.status_code == 200
    content = response.content.decode()
    assert "人工审核" in content
    assert "确认计划（仅记录审核，不执行删除）" in content
    assert "文件类型与用途" in content
    assert "专业清理建议" in content


@pytest.mark.django_db
def test_plan_review_confirm_records_without_deleting(planned_server):
    from django.contrib.auth import get_user_model
    from django.test import Client
    from django.urls import reverse

    from core.models import AuditEvent

    plan = create_plan(planned_server)
    candidate = plan.items[0]["path"]
    user = get_user_model().objects.create_user(username="reviewer")
    client = Client(HTTP_HOST="127.0.0.1")
    client.force_login(user)
    response = client.post(
        reverse("core:plan_review", args=[plan.pk]),
        {"decision": "confirm", "review_note": "旧日志已核对"},
    )
    assert response.status_code == 302
    plan.refresh_from_db()
    assert plan.status == CleanupPlan.Status.CONFIRMED
    assert plan.reviewed_by == "reviewer"
    assert plan.review_note == "旧日志已核对"
    assert plan.reviewed_at is not None
    assert AuditEvent.objects.filter(
        action="cleanup_plan_confirmed", server=planned_server
    ).exists()
    assert os.path.exists(candidate)
