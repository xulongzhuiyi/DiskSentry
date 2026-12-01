from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError

from core.models import ScanSchedule, Server, ThresholdSetting


@pytest.mark.django_db
def test_server_slug_and_local_defaults():
    server = Server.objects.create(name="本机", is_local=True)
    assert server.slug == "server"
    assert server.connection_label == "本机"
    assert server.latest_snapshot is None


@pytest.mark.django_db
def test_remote_server_validation():
    server = Server(
        name="remote",
        is_local=False,
        host="example.com",
        ssh_user="root",
        remote_project_path="/opt/disksentry",
    )
    server.full_clean()

    bad = Server(
        name="bad",
        is_local=False,
        host="bad host",
        ssh_user="root",
        remote_project_path="/opt/disksentry",
    )
    with pytest.raises(ValidationError):
        bad.full_clean()

    bad_path = Server(
        name="bad-path",
        is_local=False,
        host="example.com",
        ssh_user="root",
        remote_project_path="relative/path",
    )
    with pytest.raises(ValidationError):
        bad_path.full_clean()


@pytest.mark.django_db
def test_schedule_validation():
    server = Server.objects.create(name="srv", is_local=True)
    schedule = ScanSchedule(server=server, roots=["/var/log"], interval_minutes=30)
    schedule.full_clean()

    schedule.roots = ["relative"]
    with pytest.raises(ValidationError):
        schedule.full_clean()


@pytest.mark.django_db
def test_threshold_order():
    server = Server.objects.create(name="srv2", is_local=True)
    thresholds = ThresholdSetting(server=server, disk_warn_pct=95, disk_critical_pct=90)
    with pytest.raises(ValidationError):
        thresholds.full_clean()
