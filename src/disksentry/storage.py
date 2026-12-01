from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .models import Anomaly, Plan, ScanResult
from .util import canonical_json, iso_now, load_json

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    host TEXT NOT NULL,
    root TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    depth INTEGER NOT NULL,
    max_entries INTEGER NOT NULL,
    time_budget REAL NOT NULL,
    entries_visited INTEGER NOT NULL,
    truncated INTEGER NOT NULL,
    truncated_reason TEXT,
    status TEXT NOT NULL DEFAULT 'complete',
    notes TEXT
);

CREATE TABLE IF NOT EXISTS disk_summary (
    run_id INTEGER NOT NULL,
    mountpoint TEXT NOT NULL,
    fstype TEXT NOT NULL,
    source TEXT NOT NULL,
    total_bytes INTEGER NOT NULL,
    used_bytes INTEGER NOT NULL,
    avail_bytes INTEGER NOT NULL,
    used_pct REAL NOT NULL,
    inodes_total INTEGER,
    inodes_used INTEGER,
    inodes_pct REAL,
    PRIMARY KEY (run_id, mountpoint),
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dir_summary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    depth INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    file_count INTEGER NOT NULL,
    dir_count INTEGER NOT NULL,
    newest_mtime REAL,
    oldest_mtime REAL,
    protected INTEGER NOT NULL DEFAULT 0,
    partial INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_dir_run_bytes ON dir_summary(run_id, total_bytes DESC);
CREATE INDEX IF NOT EXISTS idx_dir_path ON dir_summary(path);

CREATE TABLE IF NOT EXISTS file_category (
    run_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    file_count INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    PRIMARY KEY (run_id, category),
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS mtime_bucket (
    run_id INTEGER NOT NULL,
    bucket TEXT NOT NULL,
    file_count INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    PRIMARY KEY (run_id, bucket),
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS large_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    category TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_large_run ON large_files(run_id, size DESC);

CREATE TABLE IF NOT EXISTS scan_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    path TEXT NOT NULL,
    error_type TEXT NOT NULL,
    message TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    baseline REAL,
    delta_pct REAL,
    severity TEXT NOT NULL,
    detail TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES scan_runs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_anomaly_run ON anomalies(run_id, severity);

CREATE TABLE IF NOT EXISTS rule_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    summary TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cleanup_plans (
    plan_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    rules TEXT NOT NULL,
    file_count INTEGER NOT NULL,
    total_bytes INTEGER NOT NULL,
    earliest_mtime REAL,
    latest_mtime REAL,
    risk TEXT NOT NULL,
    roots TEXT NOT NULL,
    category_totals TEXT NOT NULL,
    verification TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT
);

CREATE TABLE IF NOT EXISTS cleanup_plan_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id TEXT NOT NULL,
    path TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    category TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    risk TEXT NOT NULL,
    reason TEXT NOT NULL,
    dev INTEGER NOT NULL DEFAULT 0,
    ino INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (plan_id) REFERENCES cleanup_plans(plan_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_plan_items ON cleanup_plan_items(plan_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


class StorageError(RuntimeError):
    pass


def default_db_path() -> str:
    override = os.environ.get("DISKSENTRY_DB")
    if override:
        return os.path.expanduser(override)
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "disksentry", "disksentry.db")


class Storage:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = os.path.abspath(os.path.expanduser(db_path or default_db_path()))
        parent = Path(self.db_path).parent
        parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        self.initialize()

    def initialize(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.execute(
            "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(SCHEMA_VERSION),),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ---- scan runs -------------------------------------------------

    def save_scan(self, result: ScanResult) -> int:
        with self.conn:
            cursor = self.conn.execute(
                """
                INSERT INTO scan_runs(
                    host, root, started_at, finished_at, depth, max_entries,
                    time_budget, entries_visited, truncated, truncated_reason, status, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.host,
                    result.root,
                    result.started_at,
                    result.finished_at,
                    result.depth,
                    result.max_entries,
                    result.time_budget,
                    result.entries_visited,
                    1 if result.truncated else 0,
                    result.truncated_reason,
                    "truncated" if result.truncated else "complete",
                    canonical_json({"limitations": result.limitations, "args": result.args}),
                ),
            )
            run_id = int(cursor.lastrowid)
            self.conn.executemany(
                """
                INSERT INTO disk_summary(
                    run_id, mountpoint, fstype, source, total_bytes, used_bytes,
                    avail_bytes, used_pct, inodes_total, inodes_used, inodes_pct
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        d.mountpoint,
                        d.fstype,
                        d.source,
                        d.total_bytes,
                        d.used_bytes,
                        d.avail_bytes,
                        d.used_pct,
                        d.inodes_total,
                        d.inodes_used,
                        d.inodes_pct,
                    )
                    for d in result.disk
                ],
            )
            self.conn.executemany(
                """
                INSERT INTO dir_summary(
                    run_id, path, depth, total_bytes, file_count, dir_count,
                    newest_mtime, oldest_mtime, protected, partial
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        d.path,
                        d.depth,
                        d.total_bytes,
                        d.file_count,
                        d.dir_count,
                        d.newest_mtime,
                        d.oldest_mtime,
                        1 if d.protected else 0,
                        1 if d.partial else 0,
                    )
                    for d in result.dirs
                ],
            )
            self.conn.executemany(
                "INSERT INTO file_category(run_id, category, file_count, total_bytes) "
                "VALUES (?, ?, ?, ?)",
                [
                    (run_id, category, stats["count"], stats["bytes"])
                    for category, stats in result.categories.items()
                ],
            )
            self.conn.executemany(
                "INSERT INTO mtime_bucket(run_id, bucket, file_count, total_bytes) "
                "VALUES (?, ?, ?, ?)",
                [
                    (run_id, bucket, stats["count"], stats["bytes"])
                    for bucket, stats in result.mtime_buckets.items()
                ],
            )
            self.conn.executemany(
                "INSERT INTO large_files(run_id, path, size, mtime, category) "
                "VALUES (?, ?, ?, ?, ?)",
                [(run_id, f.path, f.size, f.mtime, f.category) for f in result.large_files],
            )
            self.conn.executemany(
                "INSERT INTO scan_errors(run_id, path, error_type, message) VALUES (?, ?, ?, ?)",
                [(run_id, e.path, e.error_type, e.message) for e in result.errors],
            )
        result.run_id = run_id
        return run_id

    def get_run(self, run_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM scan_runs WHERE id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def latest_run(self) -> dict | None:
        row = self.conn.execute("SELECT * FROM scan_runs ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def previous_run(self, run_id: int, root: str | None = None) -> dict | None:
        if root is None:
            row = self.conn.execute(
                "SELECT * FROM scan_runs WHERE id < ? ORDER BY id DESC LIMIT 1", (run_id,)
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT * FROM scan_runs WHERE id < ? AND root = ? ORDER BY id DESC LIMIT 1",
                (run_id, root),
            ).fetchone()
        return dict(row) if row else None

    def list_runs(self, limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM scan_runs ORDER BY id DESC LIMIT ?", (max(1, limit),)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_disk(self, run_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM disk_summary WHERE run_id = ? ORDER BY used_pct DESC", (run_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_dirs(self, run_id: int, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM dir_summary WHERE run_id = ? ORDER BY total_bytes DESC"
        params: tuple[object, ...] = (run_id,)
        if limit is not None:
            sql += " LIMIT ?"
            params = (run_id, max(1, limit))
        return [dict(row) for row in self.conn.execute(sql, params).fetchall()]

    def get_dir_map(self, run_id: int) -> dict[str, tuple[int, int]]:
        rows = self.conn.execute(
            "SELECT path, total_bytes, file_count FROM dir_summary WHERE run_id = ?", (run_id,)
        ).fetchall()
        return {row["path"]: (row["total_bytes"], row["file_count"]) for row in rows}

    def get_categories(self, run_id: int) -> dict[str, dict[str, int]]:
        rows = self.conn.execute(
            "SELECT category, file_count, total_bytes FROM file_category WHERE run_id = ? "
            "ORDER BY total_bytes DESC",
            (run_id,),
        ).fetchall()
        return {
            row["category"]: {"count": row["file_count"], "bytes": row["total_bytes"]}
            for row in rows
        }

    def get_mtime_buckets(self, run_id: int) -> dict[str, dict[str, int]]:
        rows = self.conn.execute(
            "SELECT bucket, file_count, total_bytes FROM mtime_bucket WHERE run_id = ?",
            (run_id,),
        ).fetchall()
        return {
            row["bucket"]: {"count": row["file_count"], "bytes": row["total_bytes"]} for row in rows
        }

    def get_large_files(self, run_id: int, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM large_files WHERE run_id = ? ORDER BY size DESC LIMIT ?",
            (run_id, max(1, limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_errors(self, run_id: int, limit: int = 500) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM scan_errors WHERE run_id = ? ORDER BY id LIMIT ?",
            (run_id, max(1, limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    # ---- anomalies -------------------------------------------------

    def save_anomalies(self, run_id: int, anomalies: list[Anomaly]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM anomalies WHERE run_id = ?", (run_id,))
            self.conn.executemany(
                """
                INSERT INTO anomalies(
                    run_id, kind, path, metric, value, baseline, delta_pct, severity, detail
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        a.kind,
                        a.path,
                        a.metric,
                        a.value,
                        a.baseline,
                        a.delta_pct,
                        a.severity,
                        a.detail,
                    )
                    for a in anomalies
                ],
            )

    def get_anomalies(self, run_id: int | None = None, limit: int = 200) -> list[dict]:
        if run_id is None:
            row = self.latest_run()
            if not row:
                return []
            run_id = int(row["id"])
        rows = self.conn.execute(
            "SELECT * FROM anomalies WHERE run_id = ? "
            "ORDER BY CASE severity WHEN 'critical' THEN 2 "
            "WHEN 'warning' THEN 1 ELSE 0 END DESC, id "
            "LIMIT ?",
            (run_id, max(1, limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    # ---- rules / plans ---------------------------------------------

    def save_rule_version(self, version: str, source: str, sha256: str, summary: str) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO rule_versions(version, created_at, source, sha256, summary)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(version) DO NOTHING
                """,
                (version, iso_now(), source, sha256, summary),
            )

    def save_plan(self, plan: Plan) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO cleanup_plans(
                    plan_id, created_at, rule_version, rules, file_count, total_bytes,
                    earliest_mtime, latest_mtime, risk, roots, category_totals,
                    verification, status, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan.plan_id,
                    plan.created_at,
                    plan.rule_version,
                    canonical_json(plan.rules),
                    plan.file_count,
                    plan.total_bytes,
                    plan.earliest_mtime,
                    plan.latest_mtime,
                    plan.risk,
                    canonical_json(plan.roots),
                    canonical_json(plan.category_totals),
                    canonical_json(plan.verification),
                    plan.status,
                    plan.note,
                ),
            )
            self.conn.executemany(
                """
                INSERT INTO cleanup_plan_items(
                    plan_id, path, size, mtime, category, rule_id, risk, reason, dev, ino
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        plan.plan_id,
                        item.path,
                        item.size,
                        item.mtime,
                        item.category,
                        item.rule_id,
                        item.risk,
                        item.reason,
                        item.dev,
                        item.ino,
                    )
                    for item in plan.items
                ],
            )

    def list_plans(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM cleanup_plans ORDER BY created_at DESC LIMIT ?", (max(1, limit),)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_plan(self, plan_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM cleanup_plans WHERE plan_id = ?", (plan_id,)
        ).fetchone()
        if not row:
            return None
        plan = dict(row)
        for key in ("rules", "roots", "category_totals", "verification"):
            plan[key] = load_json(plan.get(key), [])
        plan["items"] = [
            dict(item)
            for item in self.conn.execute(
                "SELECT * FROM cleanup_plan_items WHERE plan_id = ? ORDER BY size DESC",
                (plan_id,),
            ).fetchall()
        ]
        return plan

    def audit(self, actor: str, action: str, detail: object) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO audit_log(ts, actor, action, detail) VALUES (?, ?, ?, ?)",
                (iso_now(), actor, action, canonical_json(detail)),
            )
