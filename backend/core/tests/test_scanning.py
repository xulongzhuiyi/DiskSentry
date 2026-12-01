from __future__ import annotations

import os

import pytest

from core.models import Alert, ScanJob, ScanSchedule, Server, ThresholdSetting
from core.services.scanning import run_scan


@pytest.mark.django_db
def test_local_scan_creates_snapshot_and_alerts(settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    root = tmp_path / "tree"
    root.mkdir()
    (root / "a.txt").write_text("a" * 100)
    (root / "big.log").write_text("b" * 5000)

    server = Server.objects.create(name="本机测试", is_local=True)
    ScanSchedule.objects.create(
        server=server,
        roots=[str(root)],
        depth=5,
        summary_depth=5,
        summary_min_size=0,
        min_large_size=0,
        large_top=10,
        time_budget=10,
    )
    ThresholdSetting.objects.create(
        server=server,
        disk_warn_pct=0,
        disk_critical_pct=101,
        dir_growth_min_bytes=1,
        dir_growth_pct=0,
        new_dir_min_bytes=1,
        log_growth_min_bytes=1,
    )

    job = run_scan(server, trigger=ScanJob.Trigger.MANUAL)
    assert job.status == ScanJob.Status.SUCCESS
    assert job.snapshot is not None
    assert job.snapshot.root == str(root)
    assert job.snapshot.payload["run"]["root"] == str(root)
    assert job.snapshot.top_dirs
    assert server.alerts.exists()
    assert Alert.objects.filter(server=server).exists()


@pytest.mark.django_db
def test_local_scan_error_is_recorded(settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    server = Server.objects.create(name="坏路径", is_local=True)
    ScanSchedule.objects.create(server=server, roots=["/definitely/not/here"], time_budget=2)
    job = run_scan(server, trigger=ScanJob.Trigger.MANUAL)
    assert job.status == ScanJob.Status.ERROR
    assert job.error
    assert job.snapshot.status == "error"
    assert Alert.objects.filter(server=server, kind="scan_error").exists()


@pytest.mark.django_db
def test_remote_command_is_quoted(settings):
    from core.services.scanning import _remote_command

    server = Server.objects.create(
        name="remote",
        is_local=False,
        host="example.com",
        ssh_port=2222,
        ssh_user="root",
        remote_project_path="/opt/disksentry",
        remote_db_path="/tmp/agent.db",
    )
    schedule = ScanSchedule.objects.create(server=server, roots=["/var/log"], time_budget=10)
    command = _remote_command(server, schedule, "/var/log")
    assert "cd /opt/disksentry" in command
    assert "--root /var/log" in command
    assert "--json" in command
    assert os.path.sep in command
