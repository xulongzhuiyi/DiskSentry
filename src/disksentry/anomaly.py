from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import Anomaly
from .storage import Storage
from .util import human_bytes, severity_rank


@dataclass
class Thresholds:
    disk_warn_pct: float = 80.0
    disk_critical_pct: float = 90.0
    dir_growth_min_bytes: int = 1024**3
    dir_growth_pct: float = 25.0
    new_dir_min_bytes: int = 2 * 1024**3
    log_growth_min_bytes: int = 512 * 1024**2


def thresholds_from_config(config: dict[str, Any] | None) -> Thresholds:
    section = (config or {}).get("anomaly", {}) if isinstance(config, dict) else {}
    defaults = Thresholds()
    return Thresholds(
        disk_warn_pct=float(section.get("disk_warn_pct", defaults.disk_warn_pct)),
        disk_critical_pct=float(section.get("disk_critical_pct", defaults.disk_critical_pct)),
        dir_growth_min_bytes=int(
            section.get("dir_growth_min_bytes", defaults.dir_growth_min_bytes)
        ),
        dir_growth_pct=float(section.get("dir_growth_pct", defaults.dir_growth_pct)),
        new_dir_min_bytes=int(section.get("new_dir_min_bytes", defaults.new_dir_min_bytes)),
        log_growth_min_bytes=int(
            section.get("log_growth_min_bytes", defaults.log_growth_min_bytes)
        ),
    )


def detect(
    storage: Storage,
    run_id: int | None = None,
    *,
    baseline_run_id: int | None = None,
    thresholds: Thresholds | None = None,
) -> list[Anomaly]:
    thresholds = thresholds or Thresholds()
    if run_id is None:
        latest = storage.latest_run()
        if not latest:
            return []
        run_id = int(latest["id"])
    run = storage.get_run(run_id)
    if not run:
        return []

    anomalies: list[Anomaly] = []

    for disk in storage.get_disk(run_id):
        pct = float(disk["used_pct"])
        if pct >= thresholds.disk_critical_pct:
            anomalies.append(
                Anomaly(
                    kind="disk_threshold",
                    path=disk["mountpoint"],
                    metric="used_pct",
                    value=pct,
                    baseline=thresholds.disk_critical_pct,
                    severity="critical",
                    detail=(
                        f"{disk['mountpoint']} 使用率 {pct:.1f}% ≥ 严重阈值 "
                        f"{thresholds.disk_critical_pct:.1f}%"
                        f"（可用 {human_bytes(disk['avail_bytes'])}）"
                    ),
                )
            )
        elif pct >= thresholds.disk_warn_pct:
            anomalies.append(
                Anomaly(
                    kind="disk_threshold",
                    path=disk["mountpoint"],
                    metric="used_pct",
                    value=pct,
                    baseline=thresholds.disk_warn_pct,
                    severity="warning",
                    detail=(
                        f"{disk['mountpoint']} 使用率 {pct:.1f}% ≥ 预警阈值 "
                        f"{thresholds.disk_warn_pct:.1f}%"
                        f"（可用 {human_bytes(disk['avail_bytes'])}）"
                    ),
                )
            )

    baseline_id = baseline_run_id
    if baseline_id is None:
        previous = storage.previous_run(run_id, root=run["root"])
        baseline_id = int(previous["id"]) if previous else None
    if baseline_id is None:
        return sorted(
            anomalies, key=lambda item: (severity_rank(item.severity), item.value), reverse=True
        )

    current_dirs = storage.get_dir_map(run_id)
    baseline_dirs = storage.get_dir_map(baseline_id)
    for path, (current_bytes, current_files) in current_dirs.items():
        if path == run["root"]:
            continue
        baseline_entry = baseline_dirs.get(path)
        if baseline_entry is None:
            if current_bytes >= thresholds.new_dir_min_bytes:
                severity = (
                    "critical" if current_bytes >= thresholds.new_dir_min_bytes * 4 else "warning"
                )
                anomalies.append(
                    Anomaly(
                        kind="new_large_dir",
                        path=path,
                        metric="total_bytes",
                        value=float(current_bytes),
                        baseline=0.0,
                        delta_pct=None,
                        severity=severity,
                        detail=(
                            f"新出现的大目录：{human_bytes(current_bytes)}，"
                            f"{current_files} 个文件，基线快照中不存在"
                        ),
                    )
                )
            continue
        baseline_bytes = baseline_entry[0]
        delta = current_bytes - baseline_bytes
        if delta <= 0:
            continue
        pct = (delta / baseline_bytes * 100.0) if baseline_bytes > 0 else None
        if delta >= thresholds.dir_growth_min_bytes and (
            pct is None or pct >= thresholds.dir_growth_pct
        ):
            severity = (
                "critical"
                if (delta >= thresholds.dir_growth_min_bytes * 4 or (pct or 0) >= 100)
                else "warning"
            )
            pct_text = f"{pct:.1f}%" if pct is not None else "基线为 0"
            anomalies.append(
                Anomaly(
                    kind="dir_growth",
                    path=path,
                    metric="total_bytes",
                    value=float(current_bytes),
                    baseline=float(baseline_bytes),
                    delta_pct=round(pct, 2) if pct is not None else None,
                    severity=severity,
                    detail=(
                        f"目录增长 {human_bytes(delta)}（{pct_text}）："
                        f"{human_bytes(baseline_bytes)} → {human_bytes(current_bytes)}"
                    ),
                )
            )

    current_categories = storage.get_categories(run_id)
    baseline_categories = storage.get_categories(baseline_id)
    current_logs = current_categories.get("logs", {}).get("bytes", 0)
    baseline_logs = baseline_categories.get("logs", {}).get("bytes", 0)
    logs_delta = current_logs - baseline_logs
    if logs_delta >= thresholds.log_growth_min_bytes:
        anomalies.append(
            Anomaly(
                kind="log_growth",
                path=run["root"],
                metric="logs_bytes",
                value=float(current_logs),
                baseline=float(baseline_logs),
                delta_pct=round(logs_delta / baseline_logs * 100.0, 2) if baseline_logs else None,
                severity="warning"
                if logs_delta < thresholds.log_growth_min_bytes * 4
                else "critical",
                detail=(
                    f"日志类文件增长 {human_bytes(logs_delta)}："
                    f"{human_bytes(baseline_logs)} → {human_bytes(current_logs)}"
                ),
            )
        )

    return sorted(
        anomalies,
        key=lambda item: (severity_rank(item.severity), item.value),
        reverse=True,
    )


def to_dict(anomaly: Anomaly) -> dict[str, Any]:
    return {
        "kind": anomaly.kind,
        "path": anomaly.path,
        "metric": anomaly.metric,
        "value": anomaly.value,
        "baseline": anomaly.baseline,
        "delta_pct": anomaly.delta_pct,
        "severity": anomaly.severity,
        "detail": anomaly.detail,
    }
