from __future__ import annotations

import os

import pytest

from disksentry.paths import PathGuard, normalize
from disksentry.scanner import (
    ScannerError,
    disk_summary,
    find_large_files,
    inspect_path,
    scan_tree,
)


def _scan(tree, **overrides):
    params = {
        "depth": 5,
        "max_entries": 200_000,
        "time_budget": 10.0,
        "summary_depth": 5,
        "summary_min_bytes": 0,
        "max_dir_rows": 1000,
        "large_top": 20,
        "min_large_size": 0,
    }
    params.update(overrides)
    return scan_tree(PathGuard(), str(tree), **params)


def test_scan_counts_and_skips(tree):
    result = _scan(tree)
    root_path = normalize(str(tree))
    root = next(item for item in result.dirs if item.path == root_path)
    assert root.total_bytes == 1050
    assert root.file_count == 6
    assert result.symlink_count == 1
    assert result.special_count == 1
    assert result.hardlink_saved_bytes == 400
    assert result.truncated is False
    assert result.errors == []
    assert result.categories["logs"]["count"] == 1
    assert result.categories["logs"]["bytes"] == 200
    assert result.categories["documents"]["count"] == 2
    assert result.categories["documents"]["bytes"] == 150
    assert result.categories["binary"]["count"] == 1
    assert result.categories["binary"]["bytes"] == 300
    assert result.categories["other"]["count"] == 2
    assert result.large_files
    assert result.large_files[0].size == 400
    assert any("符号链接" in item for item in result.limitations)
    assert any("硬链接" in item for item in result.limitations)


def test_depth_limit_marks_partial(tree):
    result = _scan(tree, depth=0, summary_depth=5)
    root_path = normalize(str(tree))
    root = next(item for item in result.dirs if item.path == root_path)
    assert root.total_bytes == 750
    sub = next(item for item in result.dirs if item.path.endswith("/sub"))
    assert sub.partial is True
    assert any("统计深度" in item for item in result.limitations)


def test_max_entries_truncates(tree):
    result = _scan(tree, max_entries=1)
    assert result.truncated is True
    assert result.truncated_reason == "max_entries"
    assert any("截断" in item for item in result.limitations)


def test_permission_error_recorded(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root 不受目录权限限制")
    root = tmp_path / "root"
    root.mkdir()
    (root / "ok.txt").write_bytes(b"x")
    denied = root / "denied"
    denied.mkdir()
    (denied / "secret.txt").write_bytes(b"y")
    os.chmod(denied, 0)
    try:
        result = scan_tree(PathGuard(), str(root), depth=5, summary_depth=5, summary_min_bytes=0)
    finally:
        os.chmod(denied, 0o755)
    assert result.errors
    assert any(
        "Permission" in item.error_type or "Permission" in item.message for item in result.errors
    )
    assert any("读取失败" in item for item in result.limitations)


def test_inspect_path(tree):
    entries = inspect_path(PathGuard(), str(tree), depth=1, limit=100)
    paths = {entry.path for entry in entries}
    assert str(tree / "a.txt") in paths
    assert str(tree / "sub") in paths
    sub_entry = next(entry for entry in entries if entry.path == str(tree / "sub"))
    assert sub_entry.is_dir
    assert sub_entry.size == 300


def test_find_large_files(tree):
    files = find_large_files(PathGuard(), str(tree), min_size=250, limit=10, time_budget=10)
    sizes = [item.size for item in files]
    assert sizes
    assert all(size >= 250 for size in sizes)
    assert max(sizes) == 400


def test_skip_dir_callback(tree):
    result = _scan(tree, skip_dir=lambda path: path.endswith("/sub"))
    root_path = normalize(str(tree))
    root = next(item for item in result.dirs if item.path == root_path)
    assert root.total_bytes == 750
    assert all(not item.path.endswith("/sub") for item in result.dirs)
    assert any("不在允许范围" in item for item in result.limitations)


def test_disk_summary_returns_at_least_root():
    rows = disk_summary()
    assert rows
    assert any(row.mountpoint for row in rows)
    assert all(row.total_bytes >= 0 for row in rows)


def test_special_files_not_counted_as_regular(tree):
    result = _scan(tree)
    assert result.special_count == 1
    # fifo 不得进入大文件或类型统计
    assert all(not item.path.endswith("/fifo") for item in result.large_files)
    assert "fifo" not in result.categories


def test_scan_rejects_virtual_root():
    if not os.path.exists("/proc"):
        pytest.skip("当前平台没有 /proc")
    with pytest.raises(ScannerError):
        scan_tree(PathGuard(), "/proc", depth=1)
