from __future__ import annotations

import os

from disksentry.candidates import collect_candidates
from disksentry.models import Rule
from disksentry.paths import PathGuard


def _rule(root, **overrides) -> Rule:
    values = {
        "id": "logs",
        "enabled": False,
        "description": "test",
        "root": str(root),
        "include": ("*.log",),
        "exclude": (),
        "min_age_days": 30,
        "min_size_bytes": 0,
        "max_size_bytes": 0,
        "keep_newest": 0,
        "max_files": 10,
        "group_by": "directory",
        "risk": "low",
        "frequency": "manual",
    }
    values.update(overrides)
    return Rule(**values)


def test_collects_only_old_matching_files(logs_tree):
    logs, now = logs_tree
    result = collect_candidates(_rule(logs), PathGuard(), now=now)
    names = sorted(os.path.basename(item.path) for item in result.candidates)
    assert names == ["old1.log", "old2.log", "old3.log"]
    assert result.scanned_files == 5
    assert result.matched_files == 4
    assert result.total_bytes == 800


def test_keep_newest_per_directory(logs_tree):
    logs, now = logs_tree
    result = collect_candidates(_rule(logs, keep_newest=1), PathGuard(), now=now)
    names = sorted(os.path.basename(item.path) for item in result.candidates)
    assert names == ["old1.log", "old2.log"]
    assert result.kept_by_retention == 2


def test_exclude_pattern(logs_tree):
    logs, now = logs_tree
    result = collect_candidates(_rule(logs, exclude=("sub/**",)), PathGuard(), now=now)
    names = sorted(os.path.basename(item.path) for item in result.candidates)
    assert names == ["old1.log", "old2.log"]


def test_protected_directory_skipped(logs_tree):
    logs, now = logs_tree
    guard = PathGuard(extra_protected=(str(logs / "sub"),))
    result = collect_candidates(_rule(logs), guard, now=now)
    names = sorted(os.path.basename(item.path) for item in result.candidates)
    assert names == ["old1.log", "old2.log"]
    assert any(item["reason"] == "protected_directory" for item in result.skipped)


def test_protected_file_skipped(logs_tree):
    logs, now = logs_tree
    extra = logs / "extra"
    extra.mkdir()
    protected_file = extra / "old.log"
    protected_file.write_bytes(b"z" * 10)
    os.utime(protected_file, (now - 40 * 86400, now - 40 * 86400))
    guard = PathGuard(extra_protected=(str(protected_file),))
    result = collect_candidates(_rule(logs), guard, now=now)
    assert all(item.path != str(protected_file) for item in result.candidates)
    assert any(item["reason"].startswith("protected:") for item in result.skipped)


def test_symlink_not_followed(logs_tree):
    logs, now = logs_tree
    os.symlink(logs / "old1.log", logs / "link.log")
    result = collect_candidates(_rule(logs), PathGuard(), now=now)
    assert all(not item.path.endswith("link.log") for item in result.candidates)


def test_max_files_cap(logs_tree):
    logs, now = logs_tree
    result = collect_candidates(_rule(logs, max_files=1), PathGuard(), now=now)
    assert len(result.candidates) == 1
    assert any(item["reason"] == "max_files_cap" for item in result.skipped)


def test_size_filters(logs_tree):
    logs, now = logs_tree
    result = collect_candidates(
        _rule(logs, min_size_bytes=150, max_size_bytes=300), PathGuard(), now=now
    )
    assert sorted(os.path.basename(item.path) for item in result.candidates) == ["old2.log"]


def test_dry_run_does_not_touch_files(logs_tree):
    logs, now = logs_tree
    before = {path.name: os.stat(path).st_mtime_ns for path in logs.iterdir() if path.is_file()}
    collect_candidates(_rule(logs), PathGuard(), now=now)
    after = {path.name: os.stat(path).st_mtime_ns for path in logs.iterdir() if path.is_file()}
    assert before == after


def test_rule_root_rejected():
    rule = _rule("/www/wwwroot/site")
    result = collect_candidates(rule, PathGuard(), now=0)
    assert result.truncated
    assert result.truncated_reason.startswith("rule_root_rejected")
    assert result.candidates == []
