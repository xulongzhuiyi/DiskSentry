from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from core.models import ScanJob, ScanSchedule, Server


@pytest.mark.django_db
def test_due_schedule_dry_run(tmp_path):
    server = Server.objects.create(name="due", is_local=True)
    ScanSchedule.objects.create(
        server=server,
        roots=[str(tmp_path)],
        next_run_at=timezone.now() - timezone.timedelta(minutes=1),
    )
    out = StringIO()
    call_command("run_due_scans", "--dry-run", stdout=out)
    assert "due" in out.getvalue()


@pytest.mark.django_db
def test_due_schedule_runs(settings, tmp_path):
    settings.SERVER_DATA_DIR = tmp_path / "servers"
    root = tmp_path / "tree"
    root.mkdir()
    (root / "a.txt").write_text("a")
    server = Server.objects.create(name="due-run", is_local=True)
    ScanSchedule.objects.create(
        server=server,
        roots=[str(root)],
        depth=2,
        time_budget=10,
        next_run_at=timezone.now() - timezone.timedelta(minutes=1),
    )
    out = StringIO()
    call_command("run_due_scans", stdout=out)
    assert ScanJob.objects.filter(server=server).exists()
    assert "job=" in out.getvalue()
