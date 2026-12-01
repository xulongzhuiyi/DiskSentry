from __future__ import annotations

from disksentry.models import Anomaly, Candidate, Plan
from disksentry.paths import PathGuard
from disksentry.scanner import scan_tree


def _scan(tree):
    return scan_tree(
        PathGuard(),
        str(tree),
        depth=5,
        summary_depth=5,
        summary_min_bytes=0,
        max_dir_rows=1000,
        large_top=10,
        min_large_size=0,
    )


def test_save_and_read_scan(storage, tree):
    result = _scan(tree)
    run_id = storage.save_scan(result)
    assert result.run_id == run_id
    run = storage.get_run(run_id)
    assert run and run["root"] == result.root
    assert storage.latest_run()["id"] == run_id
    assert storage.get_disk(run_id)
    assert storage.get_dirs(run_id)
    assert storage.get_dir_map(run_id)
    assert storage.get_categories(run_id)["logs"]["count"] == 1
    assert storage.get_mtime_buckets(run_id)
    assert storage.get_large_files(run_id)
    assert storage.get_errors(run_id) == []
    assert storage.previous_run(run_id) is None


def test_two_runs_and_previous(storage, tree):
    first = storage.save_scan(_scan(tree))
    second = storage.save_scan(_scan(tree))
    assert storage.previous_run(second)["id"] == first
    assert len(storage.list_runs()) == 2


def test_previous_run_scoped_by_root(storage, tmp_path):
    root_a = tmp_path / "root-a"
    root_b = tmp_path / "root-b"
    root_a.mkdir()
    root_b.mkdir()
    (root_a / "a.txt").write_text("a")
    (root_b / "b.txt").write_text("b")
    first_a = storage.save_scan(_scan(root_a))
    run_b = storage.save_scan(_scan(root_b))
    second_a = storage.save_scan(_scan(root_a))
    assert storage.previous_run(second_a)["id"] == run_b
    assert storage.previous_run(second_a, root=str(root_a))["id"] == first_a


def test_anomalies_roundtrip(storage, tree):
    run_id = storage.save_scan(_scan(tree))
    anomalies = [
        Anomaly("dir_growth", "/var/log/x", "total_bytes", 10.0, 5.0, 100.0, "critical", "detail")
    ]
    storage.save_anomalies(run_id, anomalies)
    rows = storage.get_anomalies(run_id)
    assert len(rows) == 1
    assert rows[0]["kind"] == "dir_growth"
    assert rows[0]["severity"] == "critical"


def test_rule_version_idempotent(storage):
    storage.save_rule_version("v1", "config", "v1", "summary")
    storage.save_rule_version("v1", "config", "v1", "summary")
    rows = storage.conn.execute("SELECT COUNT(*) AS n FROM rule_versions").fetchone()
    assert rows["n"] == 1


def test_plan_roundtrip(storage):
    item = Candidate(
        path="/var/log/example/old.log",
        size=100,
        mtime=1_700_000_000.0,
        category="logs",
        rule_id="logs",
        risk="low",
        reason="test",
        dev=1,
        ino=2,
    )
    plan = Plan(
        plan_id="plan-test",
        created_at="2026-12-01T00:00:00+00:00",
        rule_version="v1",
        rules=["logs"],
        file_count=1,
        total_bytes=100,
        earliest_mtime=item.mtime,
        latest_mtime=item.mtime,
        risk="low",
        category_totals={"logs": {"count": 1, "bytes": 100}},
        roots=["/var/log/example"],
        items=[item],
        verification=["check"],
        status="pending_approval",
        note="dry-run",
    )
    storage.save_plan(plan)
    loaded = storage.get_plan("plan-test")
    assert loaded
    assert loaded["rules"] == ["logs"]
    assert loaded["items"][0]["path"] == item.path
    assert storage.list_plans()[0]["plan_id"] == "plan-test"


def test_audit_log(storage):
    storage.audit("tester", "test_action", {"a": 1})
    row = storage.conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert row["actor"] == "tester"
    assert row["action"] == "test_action"
