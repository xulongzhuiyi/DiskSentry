from __future__ import annotations

import fcntl
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.models import ScanJob
from core.services.scanning import due_schedules, run_scan


class Command(BaseCommand):
    help = "Run scans for schedules whose next_run_at is due. Intended for launchd/cron."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only list due schedules.")
        parser.add_argument("--limit", type=int, default=10, help="Max schedules per run.")

    def handle(self, *args, **options):
        schedules = list(due_schedules(options["limit"]))
        if options["dry_run"]:
            if not schedules:
                self.stdout.write("没有到期的扫描计划。")
            for schedule in schedules:
                self.stdout.write(
                    f"[dry-run] {schedule.server.name} "
                    f"next_run_at={schedule.next_run_at.isoformat()}"
                )
            return
        if not schedules:
            self.stdout.write("没有到期的扫描计划。")
            return

        lock_path = Path(settings.DISKSENTRY_SCHEDULER_LOCK)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("w") as lock_file:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.stderr.write("另一个调度进程正在运行，跳过本轮。")
                return
            for schedule in schedules:
                self.stdout.write(f"扫描 {schedule.server.name} ...")
                job = run_scan(schedule.server, trigger=ScanJob.Trigger.SCHEDULE)
                self.stdout.write(
                    f"  -> job={job.pk} status={job.status} "
                    f"error={job.error.splitlines()[0] if job.error else '-'}"
                )
