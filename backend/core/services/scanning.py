from __future__ import annotations

import json
import logging
import os
import shlex
import subprocess
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from disksentry.anomaly import detect
from disksentry.paths import PathGuard
from disksentry.reports import render_json
from disksentry.scanner import scan_tree
from disksentry.storage import Storage

from ..models import (
    HOST_RE,
    PATH_RE,
    PYTHON_RE,
    Alert,
    AuditEvent,
    CleanupPlan,
    HandlingPolicy,
    ScanJob,
    ScanSchedule,
    ScanSnapshot,
    Server,
    ThresholdSetting,
)
from .ai import AIServiceError, analyze_snapshot
from .notifications import notify_alert
from .thresholds import get_thresholds

logger = logging.getLogger("core")


class ScanError(RuntimeError):
    pass


def _ensure_related(server: Server) -> tuple[ScanSchedule, ThresholdSetting, HandlingPolicy]:
    schedule, _ = ScanSchedule.objects.get_or_create(server=server)
    thresholds, _ = ThresholdSetting.objects.get_or_create(server=server)
    policy, _ = HandlingPolicy.objects.get_or_create(server=server)
    return schedule, thresholds, policy


def local_db_path(server: Server) -> Path:
    settings.SERVER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    return settings.SERVER_DATA_DIR / f"server-{server.pk}.db"


def _scan_local(server: Server, schedule: ScanSchedule, root: str) -> tuple[dict, bool, str]:
    guard = PathGuard()
    storage = Storage(str(local_db_path(server)))
    try:
        result = scan_tree(
            guard,
            root,
            depth=schedule.depth,
            max_entries=schedule.max_entries,
            time_budget=schedule.time_budget,
            one_filesystem=schedule.one_filesystem,
            summary_depth=schedule.summary_depth,
            summary_min_bytes=schedule.summary_min_size,
            max_dir_rows=5000,
            large_top=schedule.large_top,
            min_large_size=schedule.min_large_size,
        )
        run_id = storage.save_scan(result)
        anomalies = detect(storage, run_id, thresholds=get_thresholds(server))
        storage.save_anomalies(run_id, anomalies)
        payload = render_json(storage, run_id)
        status = ScanSnapshot.Status.PARTIAL if result.truncated else ScanSnapshot.Status.SUCCESS
        return payload, result.truncated, status
    finally:
        storage.close()


def validate_remote(server: Server) -> None:
    if server.is_local:
        raise ScanError("本机服务器不需要 SSH")
    if not server.host or not HOST_RE.match(server.host):
        raise ScanError("远程 host 不合法")
    if not server.ssh_user or not HOST_RE.match(server.ssh_user):
        raise ScanError("SSH 用户不合法")
    if (
        not PATH_RE.match(server.remote_project_path)
        or ".." in Path(server.remote_project_path).parts
    ):
        raise ScanError("远程项目路径不合法")
    if not PATH_RE.match(server.remote_db_path) or ".." in Path(server.remote_db_path).parts:
        raise ScanError("远程数据库路径不合法")
    if server.remote_config_path and (
        not PATH_RE.match(server.remote_config_path)
        or ".." in Path(server.remote_config_path).parts
    ):
        raise ScanError("远程配置路径不合法")
    if not PYTHON_RE.match(server.remote_python):
        raise ScanError("远程 Python 命令不合法")
    if not (1 <= int(server.ssh_port) <= 65535):
        raise ScanError("SSH 端口不合法")


def remote_exec(server: Server, command: str, *, timeout: int | None = None) -> str:
    validate_remote(server)
    ssh = [
        "ssh",
        "-p",
        str(server.ssh_port),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=15",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        "ServerAliveInterval=30",
    ]
    if server.ssh_key_path:
        ssh += ["-i", os.path.expanduser(server.ssh_key_path)]
    ssh += [f"{server.ssh_user}@{server.host}", command]
    try:
        proc = subprocess.run(
            ssh,
            capture_output=True,
            text=True,
            timeout=timeout or settings.DISKSENTRY_REMOTE_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        limit = timeout or settings.DISKSENTRY_REMOTE_TIMEOUT
        raise ScanError(f"远程命令超时（{limit}s）") from exc
    except OSError as exc:
        raise ScanError(f"无法启动 SSH: {type(exc).__name__}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip().splitlines()
        tail = " | ".join(detail[-3:])[:500]
        raise ScanError(f"远程命令失败（rc={proc.returncode}）: {tail}")
    return proc.stdout


def _remote_command(server: Server, schedule: ScanSchedule, root: str) -> str:
    args = [
        server.remote_python,
        "-m",
        "disksentry",
        "--quiet",
        "--db",
        server.remote_db_path,
    ]
    if server.remote_config_path:
        args += ["--config", server.remote_config_path]
    args += [
        "scan",
        "--root",
        root,
        "--depth",
        str(schedule.depth),
        "--max-entries",
        str(schedule.max_entries),
        "--time-budget",
        str(schedule.time_budget),
        "--summary-depth",
        str(schedule.summary_depth),
        "--summary-min-size",
        str(schedule.summary_min_size),
        "--large-top",
        str(schedule.large_top),
        "--min-large-size",
        str(schedule.min_large_size),
    ]
    if not schedule.one_filesystem:
        args.append("--cross-filesystem")
    thresholds = get_thresholds(server)
    args += [
        "--disk-warn-pct",
        str(thresholds.disk_warn_pct),
        "--disk-critical-pct",
        str(thresholds.disk_critical_pct),
        "--dir-growth-min-bytes",
        str(thresholds.dir_growth_min_bytes),
        "--dir-growth-pct",
        str(thresholds.dir_growth_pct),
        "--new-dir-min-bytes",
        str(thresholds.new_dir_min_bytes),
        "--log-growth-min-bytes",
        str(thresholds.log_growth_min_bytes),
        "--json",
    ]
    quoted = " ".join(shlex.quote(item) for item in args)
    return f"cd {shlex.quote(server.remote_project_path)} && PYTHONPATH=src {quoted}"


def _scan_remote(server: Server, schedule: ScanSchedule, root: str) -> tuple[dict, bool, str]:
    proc_stdout = remote_exec(server, _remote_command(server, schedule, root))
    try:
        payload = json.loads(proc_stdout)
    except ValueError as exc:
        raise ScanError("远程扫描输出不是 JSON") from exc
    if not isinstance(payload, dict) or "run" not in payload:
        raise ScanError("远程扫描输出缺少 run 字段")
    run = payload.get("run") or {}
    truncated = bool(run.get("truncated"))
    status = ScanSnapshot.Status.PARTIAL if truncated else ScanSnapshot.Status.SUCCESS
    return payload, truncated, status


def _create_alerts(server: Server, snapshot: ScanSnapshot) -> list[Alert]:
    created: list[Alert] = []
    for item in snapshot.anomalies:
        severity = str(item.get("severity", "warning"))
        if severity not in {"info", "warning", "critical"}:
            severity = "warning"
        alert, was_created = Alert.objects.update_or_create(
            server=server,
            snapshot=snapshot,
            kind=str(item.get("kind", "anomaly"))[:64],
            path=str(item.get("path", ""))[:500],
            defaults={
                "severity": severity,
                "detail": str(item.get("detail", ""))[:4000],
            },
        )
        if was_created:
            created.append(alert)
            notify_alert(alert)
    if snapshot.status == ScanSnapshot.Status.ERROR:
        alert = Alert.objects.create(
            server=server,
            snapshot=snapshot,
            severity=Alert.Severity.WARNING,
            kind="scan_error",
            path=snapshot.root[:500],
            detail=(snapshot.error or "扫描失败")[:4000],
        )
        created.append(alert)
        notify_alert(alert)
    return created


def run_scan(server: Server, trigger: str = ScanJob.Trigger.MANUAL) -> ScanJob:
    schedule, thresholds, policy = _ensure_related(server)
    started = timezone.now()
    job = ScanJob.objects.create(
        server=server, trigger=trigger, status=ScanJob.Status.RUNNING, started_at=started
    )
    roots = schedule.roots or ["/"]
    errors: list[str] = []
    last_snapshot: ScanSnapshot | None = None
    succeeded = 0
    for root in roots:
        root_started = timezone.now()
        try:
            if server.is_local:
                payload, truncated, status = _scan_local(server, schedule, root)
            else:
                payload, truncated, status = _scan_remote(server, schedule, root)
            snapshot = ScanSnapshot.objects.create(
                server=server,
                root=root,
                status=status,
                truncated=truncated,
                payload=payload,
                started_at=root_started,
                finished_at=timezone.now(),
            )
            last_snapshot = snapshot
            _create_alerts(server, snapshot)
            if policy.mode == HandlingPolicy.Mode.AI_ASSIST:
                try:
                    analyze_snapshot(snapshot)
                except AIServiceError as exc:
                    logger.warning("AI analysis skipped for snapshot %s: %s", snapshot.pk, exc)
            succeeded += 1
        except Exception as exc:  # noqa: BLE001 - one root failure must not stop others
            message = str(exc) or type(exc).__name__
            errors.append(f"{root}: {message}")
            snapshot = ScanSnapshot.objects.create(
                server=server,
                root=root,
                status=ScanSnapshot.Status.ERROR,
                error=message[:4000],
                started_at=root_started,
                finished_at=timezone.now(),
            )
            last_snapshot = snapshot
            _create_alerts(server, snapshot)
            logger.warning("scan failed for %s %s: %s", server.name, root, message)

    finished = timezone.now()
    if errors and succeeded:
        job.status = ScanJob.Status.PARTIAL
    elif errors:
        job.status = ScanJob.Status.ERROR
    else:
        job.status = ScanJob.Status.SUCCESS
    job.finished_at = finished
    job.error = "\n".join(errors)[:8000]
    job.snapshot = last_snapshot
    job.save(update_fields=["status", "finished_at", "error", "snapshot"])

    server.last_scan_at = finished
    server.last_status = job.status
    server.last_error = job.error
    server.save(update_fields=["last_scan_at", "last_status", "last_error"])
    schedule.mark_ran(finished)

    if (
        policy.mode == HandlingPolicy.Mode.AUTO_PLAN
        and last_snapshot is not None
        and last_snapshot.status != ScanSnapshot.Status.ERROR
    ):
        try:
            from .plans import PlanError, create_plan

            plan = create_plan(
                server,
                snapshot=last_snapshot,
                trigger=CleanupPlan.Trigger.AUTO,
                note="扫描完成后自动生成（Dry-run，仅候选，不删除）",
            )
            AuditEvent.objects.create(
                action="cleanup_plan_auto",
                server=server,
                detail={
                    "plan_id": plan.plan_id,
                    "status": plan.status,
                    "file_count": plan.file_count,
                    "total_bytes": plan.total_bytes,
                },
            )
        except PlanError as exc:
            logger.warning("auto_plan skipped for %s: %s", server.name, exc)
            AuditEvent.objects.create(
                action="cleanup_plan_auto_failed",
                server=server,
                detail={"error": str(exc)[:500]},
            )

    AuditEvent.objects.create(
        action="scan",
        server=server,
        detail={
            "job_id": job.pk,
            "trigger": trigger,
            "status": job.status,
            "roots": roots,
            "errors": errors,
        },
    )
    return job


def due_schedules(limit: int = 10):
    now = timezone.now()
    return (
        ScanSchedule.objects.filter(enabled=True, server__enabled=True, next_run_at__lte=now)
        .select_related("server")
        .order_by("next_run_at")[:limit]
    )
