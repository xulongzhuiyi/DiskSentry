from __future__ import annotations

from disksentry.anomaly import Thresholds, detect
from disksentry.paths import PathGuard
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


def test_growth_new_dir_and_logs(storage, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    sub = root / "sub"
    sub.mkdir()
    (sub / "a.log").write_bytes(b"x" * 100)
    first = storage.save_scan(_scan(root))

    (sub / "b.log").write_bytes(b"y" * 5000)
    newdir = root / "newdir"
    newdir.mkdir()
    (newdir / "f.bin").write_bytes(b"z" * 2000)
    second = storage.save_scan(_scan(root))

    thresholds = Thresholds(
        disk_warn_pct=0.0,
        disk_critical_pct=101.0,
        dir_growth_min_bytes=1,
        dir_growth_pct=0.0,
        new_dir_min_bytes=1,
        log_growth_min_bytes=1,
    )
    anomalies = detect(storage, second, thresholds=thresholds)
    kinds = {item.kind for item in anomalies}
    assert "dir_growth" in kinds
    assert "new_large_dir" in kinds
    assert "log_growth" in kinds
    assert any(item.path.endswith("/sub") for item in anomalies if item.kind == "dir_growth")
    assert any(item.path.endswith("/newdir") for item in anomalies if item.kind == "new_large_dir")
    assert storage.previous_run(second)["id"] == first


def test_no_anomalies_without_baseline(storage, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (root / "a.txt").write_bytes(b"x")
    run_id = storage.save_scan(_scan(root))
    thresholds = Thresholds(
        disk_warn_pct=99.0,
        disk_critical_pct=100.0,
        dir_growth_min_bytes=10**12,
        dir_growth_pct=100.0,
        new_dir_min_bytes=10**12,
        log_growth_min_bytes=10**12,
    )
    assert detect(storage, run_id, thresholds=thresholds) == []
