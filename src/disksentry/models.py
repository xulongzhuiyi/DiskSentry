from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DiskInfo:
    mountpoint: str
    fstype: str
    source: str
    total_bytes: int
    used_bytes: int
    avail_bytes: int
    used_pct: float
    inodes_total: int | None = None
    inodes_used: int | None = None
    inodes_pct: float | None = None


@dataclass
class DirSummary:
    path: str
    depth: int
    total_bytes: int
    file_count: int
    dir_count: int
    newest_mtime: float | None
    oldest_mtime: float | None
    protected: bool = False
    partial: bool = False


@dataclass
class FileRecord:
    path: str
    size: int
    mtime: float
    category: str = "other"


@dataclass
class ScanError:
    path: str
    error_type: str
    message: str


@dataclass
class ScanResult:
    root: str
    started_at: str
    finished_at: str
    depth: int
    max_entries: int
    time_budget: float
    entries_visited: int
    truncated: bool
    truncated_reason: str | None
    disk: list[DiskInfo] = field(default_factory=list)
    dirs: list[DirSummary] = field(default_factory=list)
    categories: dict[str, dict[str, int]] = field(default_factory=dict)
    mtime_buckets: dict[str, dict[str, int]] = field(default_factory=dict)
    large_files: list[FileRecord] = field(default_factory=list)
    symlink_count: int = 0
    special_count: int = 0
    hardlink_saved_bytes: int = 0
    errors: list[ScanError] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    host: str = ""
    args: dict = field(default_factory=dict)
    run_id: int | None = None


@dataclass
class Anomaly:
    kind: str
    path: str
    metric: str
    value: float
    baseline: float | None = None
    delta_pct: float | None = None
    severity: str = "info"
    detail: str = ""


@dataclass
class Rule:
    id: str
    enabled: bool = False
    description: str = ""
    root: str = ""
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    min_age_days: int = 30
    min_size_bytes: int = 0
    max_size_bytes: int = 0
    keep_newest: int = 0
    max_files: int = 500
    group_by: str = "directory"
    risk: str = "low"
    frequency: str = "manual"


@dataclass
class Candidate:
    path: str
    size: int
    mtime: float
    category: str
    rule_id: str
    risk: str
    reason: str
    dev: int = 0
    ino: int = 0


@dataclass
class Plan:
    plan_id: str
    created_at: str
    rule_version: str
    rules: list[str]
    file_count: int
    total_bytes: int
    earliest_mtime: float | None
    latest_mtime: float | None
    risk: str
    category_totals: dict[str, dict[str, int]]
    roots: list[str]
    items: list[Candidate]
    verification: list[str]
    status: str = "pending_approval"
    note: str = ""


@dataclass
class InspectEntry:
    path: str
    is_dir: bool
    size: int
    file_count: int
    mtime: float | None
    protected: bool
    partial: bool = False
