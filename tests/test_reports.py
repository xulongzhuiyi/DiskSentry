from __future__ import annotations

from disksentry.paths import PathGuard
from disksentry.preview import build_plan
from disksentry.reports import (
    compare_runs,
    render_ai_summary,
    render_compare_markdown,
    render_json,
    render_markdown,
    render_plan_markdown,
)
from disksentry.rules import parse_config
from disksentry.scanner import scan_tree


def _scan(root):
    return scan_tree(
        PathGuard(),
        str(root),
        depth=5,
        summary_depth=5,
        summary_min_bytes=0,
        max_dir_rows=1000,
        large_top=20,
        min_large_size=0,
    )


def test_markdown_report_sections(storage, tree):
    run_id = storage.save_scan(_scan(tree))
    text = render_markdown(storage, run_id)
    for heading in (
        "# DiskSentry 扫描报告",
        "## 磁盘与挂载",
        "## 目录 Top",
        "## 大文件 Top",
        "## 文件类型",
        "## 修改时间分布",
        "## 异常",
        "## 统计限制与说明",
    ):
        assert heading in text
    assert "未读取文件内容" in text


def test_json_report_keys(storage, tree):
    run_id = storage.save_scan(_scan(tree))
    data = render_json(storage, run_id)
    assert set(data) >= {
        "run",
        "disk",
        "top_dirs",
        "large_files",
        "categories",
        "mtime_buckets",
        "anomalies",
        "errors",
        "limitations",
    }
    assert data["run"]["id"] == run_id


def test_ai_summary_redacts_user_paths(storage, tree):
    run_id = storage.save_scan(_scan(tree))
    text = render_ai_summary(storage, run_id, redact=True)
    assert "AI 分析摘要" in text
    assert "/home/" not in text
    assert "不可信数据" in text


def test_compare_and_plan_markdown(storage, tree, logs_tree):
    first = storage.save_scan(_scan(tree))
    (tree / "big.bin").write_bytes(b"x" * 5000)
    second = storage.save_scan(_scan(tree))
    data = compare_runs(storage, second, first, limit=10)
    text = render_compare_markdown(data)
    assert "快照比较" in text
    assert "目录变化 Top" in text

    logs, now = logs_tree
    ruleset = parse_config(
        {
            "schema_version": 1,
            "anomaly": {},
            "rules": [
                {
                    "id": "logs",
                    "enabled": False,
                    "root": str(logs),
                    "include": ["*.log"],
                    "min_age_days": 30,
                }
            ],
        },
        guard=PathGuard(),
    )
    plan, _ = build_plan(ruleset, ["logs"], PathGuard(), storage, now=now)
    plan_text = render_plan_markdown(plan)
    assert "Dry-run，不执行" in plan_text
    assert plan.plan_id in plan_text
    assert "执行前必须重新校验" in plan_text
