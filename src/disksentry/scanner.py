from __future__ import annotations

import fnmatch
import heapq
import os
import stat as stat_module
import time
from dataclasses import dataclass, field
from typing import Callable

from .models import DirSummary, DiskInfo, FileRecord, InspectEntry, ScanError, ScanResult
from .mounts import MountTable
from .paths import PathError, PathGuard, normalize
from .util import MTIME_BUCKETS, file_category, hostname, iso_now, mtime_bucket

DEFAULT_EXCLUDES: tuple[str, ...] = (
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/snap",
    "/boot",
    "/lost+found",
    "/var/lib/docker",
    "/var/lib/containers",
)

MAX_RECORDED_ERRORS = 500


class ScannerError(RuntimeError):
    pass


@dataclass
class _Budget:
    max_entries: int
    seconds: float
    started: float = field(default_factory=time.monotonic)
    entries: int = 0
    truncated: bool = False
    reason: str | None = None

    def tick(self, amount: int = 1) -> bool:
        self.entries += amount
        if self.max_entries > 0 and self.entries >= self.max_entries:
            self.truncated = True
            self.reason = "max_entries"
            return False
        if self.seconds > 0 and (time.monotonic() - self.started) >= self.seconds:
            self.truncated = True
            self.reason = "time_budget"
            return False
        return True


@dataclass
class _Node:
    path: str
    depth: int
    own_bytes: int = 0
    own_files: int = 0
    child_dirs: int = 0
    children: list[int] = field(default_factory=list)
    total_bytes: int = 0
    file_count: int = 0
    dir_count: int = 0
    newest: float | None = None
    oldest: float | None = None
    protected: bool = False
    partial: bool = False
    error_count: int = 0


def _max_opt(a: float | None, b: float | None) -> float | None:
    if a is None:
        return b
    if b is None:
        return a
    return max(a, b)


def _min_opt(a: float | None, b: float | None) -> float | None:
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)


def matches_any(path: str, patterns: tuple[str, ...] | list[str]) -> bool:
    name = os.path.basename(path)
    for raw in patterns:
        pattern = str(raw).strip().rstrip("/")
        if not pattern:
            continue
        if pattern.startswith("/"):
            if (
                path == pattern
                or path.startswith(pattern + "/")
                or fnmatch.fnmatchcase(path, pattern)
            ):
                return True
        else:
            if fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(path, pattern):
                return True
    return False


def disk_summary(mount_table: MountTable | None = None) -> list[DiskInfo]:
    table = mount_table or MountTable()
    by_device: dict[str, DiskInfo] = {}
    for mount in table.mounts:
        if mount.is_virtual:
            continue
        mountpoint = mount.mountpoint
        try:
            statvfs = os.statvfs(mountpoint)
            device = str(os.stat(mountpoint).st_dev)
        except OSError:
            continue
        fragment = statvfs.f_frsize or statvfs.f_bsize or 4096
        total = statvfs.f_blocks * fragment
        free = statvfs.f_bfree * fragment
        avail = statvfs.f_bavail * fragment
        used = max(0, total - free)
        denominator = used + avail
        pct = (used / denominator * 100.0) if denominator else 0.0
        inodes_total = statvfs.f_files
        inodes_used = inodes_total - statvfs.f_ffree if inodes_total else 0
        inodes_pct = (inodes_used / inodes_total * 100.0) if inodes_total else None
        info = DiskInfo(
            mountpoint=mountpoint,
            fstype=mount.fstype,
            source=mount.source,
            total_bytes=total,
            used_bytes=used,
            avail_bytes=avail,
            used_pct=round(pct, 2),
            inodes_total=inodes_total,
            inodes_used=inodes_used,
            inodes_pct=round(inodes_pct, 2) if inodes_pct is not None else None,
        )
        existing = by_device.get(device)
        if existing is None or len(info.mountpoint) < len(existing.mountpoint):
            by_device[device] = info
    if not by_device:
        try:
            statvfs = os.statvfs("/")
            fragment = statvfs.f_frsize or statvfs.f_bsize or 4096
            total = statvfs.f_blocks * fragment
            free = statvfs.f_bfree * fragment
            avail = statvfs.f_bavail * fragment
            used = max(0, total - free)
            denominator = used + avail
            by_device["/"] = DiskInfo(
                "/",
                "unknown",
                "",
                total,
                used,
                avail,
                round(used / denominator * 100.0, 2) if denominator else 0.0,
            )
        except OSError:
            pass
    return sorted(by_device.values(), key=lambda item: item.mountpoint)


def scan_tree(
    guard: PathGuard,
    root: str,
    *,
    depth: int = 2,
    max_entries: int = 200_000,
    time_budget: float = 120.0,
    exclude: tuple[str, ...] = (),
    one_filesystem: bool = True,
    summary_depth: int = 3,
    summary_min_bytes: int = 1024**3,
    max_dir_rows: int = 5000,
    large_top: int = 100,
    min_large_size: int = 100 * 1024**2,
    include_hidden: bool = True,
    skip_dir: Callable[[str], bool] | None = None,
) -> ScanResult:
    started_at = iso_now()
    root = normalize(root)
    decision = guard.check_read(root)
    if not decision.allowed:
        raise ScannerError(f"根路径禁止扫描: {decision.reason}")
    try:
        root_stat = os.stat(root)
    except OSError as exc:
        raise ScannerError(f"无法读取根路径 {root}: {exc}") from exc
    if not stat_module.S_ISDIR(root_stat.st_mode):
        raise ScannerError(f"根路径不是目录: {root}")

    mount_table = MountTable()
    if mount_table.is_virtual_path(root):
        raise ScannerError(f"根路径位于虚拟文件系统: {root}")

    patterns = tuple(DEFAULT_EXCLUDES) + tuple(exclude)
    budget = _Budget(max_entries=max_entries, seconds=time_budget)
    now = time.time()
    nodes: list[_Node] = [_Node(root, 0)]
    stack: list[int] = [0]
    errors: list[ScanError] = []
    error_total = 0
    categories: dict[str, dict[str, int]] = {}
    buckets: dict[str, dict[str, int]] = {
        bucket: {"count": 0, "bytes": 0} for bucket in MTIME_BUCKETS
    }
    large_heap: list[tuple[int, str, float, str]] = []
    seen_hardlinks: set[tuple[int, int]] = set()
    symlink_count = 0
    special_count = 0
    hardlink_saved = 0
    skipped_mounts = 0
    skipped_dirs = 0
    stop = False

    def record_error(path: str, exc: OSError) -> None:
        nonlocal error_total
        error_total += 1
        if len(errors) < MAX_RECORDED_ERRORS:
            errors.append(ScanError(path, type(exc).__name__, str(exc)))

    while stack and not stop:
        index = stack.pop()
        node = nodes[index]
        node.protected = guard.is_protected(node.path)
        if node.depth > depth:
            node.partial = True
            continue
        try:
            iterator = os.scandir(node.path)
        except OSError as exc:
            record_error(node.path, exc)
            node.partial = True
            continue
        with iterator:
            for entry in iterator:
                if not budget.tick():
                    stop = True
                    break
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    record_error(entry.path, exc)
                    continue
                mode = entry_stat.st_mode
                if stat_module.S_ISLNK(mode):
                    symlink_count += 1
                    continue
                if not include_hidden and entry.name.startswith("."):
                    continue
                if stat_module.S_ISDIR(mode):
                    child_path = entry.path
                    if skip_dir is not None and skip_dir(child_path):
                        skipped_dirs += 1
                        continue
                    if matches_any(child_path, patterns):
                        continue
                    if one_filesystem and entry_stat.st_dev != root_stat.st_dev:
                        skipped_mounts += 1
                        continue
                    if mount_table.is_virtual_path(child_path):
                        skipped_mounts += 1
                        continue
                    child = _Node(child_path, node.depth + 1)
                    if child.depth > depth:
                        child.partial = True
                        node.partial = True
                    else:
                        stack.append(len(nodes))
                    node.children.append(len(nodes))
                    nodes.append(child)
                    node.child_dirs += 1
                    continue
                if stat_module.S_ISREG(mode):
                    size = entry_stat.st_size
                    counted = size
                    if entry_stat.st_nlink > 1:
                        key = (entry_stat.st_dev, entry_stat.st_ino)
                        if key in seen_hardlinks:
                            counted = 0
                            hardlink_saved += size
                        else:
                            seen_hardlinks.add(key)
                    node.own_bytes += counted
                    node.own_files += 1
                    node.newest = _max_opt(node.newest, entry_stat.st_mtime)
                    node.oldest = _min_opt(node.oldest, entry_stat.st_mtime)
                    category = file_category(entry.name)
                    stats = categories.setdefault(category, {"count": 0, "bytes": 0})
                    stats["count"] += 1
                    stats["bytes"] += counted
                    bucket = mtime_bucket(entry_stat.st_mtime, now)
                    bucket_stats = buckets.setdefault(bucket, {"count": 0, "bytes": 0})
                    bucket_stats["count"] += 1
                    bucket_stats["bytes"] += counted
                    if size >= min_large_size and large_top > 0:
                        item = (size, entry.path, entry_stat.st_mtime, category)
                        if len(large_heap) < large_top:
                            heapq.heappush(large_heap, item)
                        elif size > large_heap[0][0]:
                            heapq.heapreplace(large_heap, item)
                    continue
                special_count += 1

    if stop:
        budget.truncated = True
        nodes[0].partial = True

    for node in reversed(nodes):
        for child_index in node.children:
            child = nodes[child_index]
            node.total_bytes += child.total_bytes
            node.file_count += child.file_count
            node.dir_count += child.dir_count
            node.newest = _max_opt(node.newest, child.newest)
            node.oldest = _min_opt(node.oldest, child.oldest)
        node.total_bytes += node.own_bytes
        node.file_count += node.own_files

    selected = [
        node
        for node in nodes
        if node.depth <= summary_depth or node.total_bytes >= summary_min_bytes
    ]
    dirs_capped = False
    if len(selected) > max_dir_rows and max_dir_rows > 0:
        dirs_capped = True
        keep = [node for node in selected if node.depth <= 1]
        rest = sorted(
            (node for node in selected if node.depth > 1),
            key=lambda node: node.total_bytes,
            reverse=True,
        )
        selected = keep + rest[: max(0, max_dir_rows - len(keep))]

    dirs = [
        DirSummary(
            path=node.path,
            depth=node.depth,
            total_bytes=node.total_bytes,
            file_count=node.file_count,
            dir_count=node.dir_count,
            newest_mtime=node.newest,
            oldest_mtime=node.oldest,
            protected=node.protected,
            partial=node.partial,
        )
        for node in sorted(selected, key=lambda node: node.total_bytes, reverse=True)
    ]

    large_files = [
        FileRecord(path=path, size=size, mtime=mtime, category=category)
        for size, path, mtime, category in sorted(
            large_heap, key=lambda item: item[0], reverse=True
        )
    ]

    limitations: list[str] = []
    if any(node.partial and node.child_dirs > 0 for node in nodes):
        limitations.append(
            f"统计深度为 {depth}：目录大小是已访问层级的部分统计，不是完整递归大小；"
            "需要完整大小请增大 --depth、--max-entries 与 --time-budget"
        )
    if budget.truncated:
        limitations.append(
            f"扫描被截断（{budget.reason}），结果不完整；已访问 {budget.entries} 个条目"
        )
    if one_filesystem:
        limitations.append("默认不跨文件系统；其他挂载点的空间未纳入本根扫描")
    if skipped_mounts:
        limitations.append(f"跳过 {skipped_mounts} 个跨挂载点或虚拟文件系统目录")
    if skipped_dirs:
        limitations.append(f"跳过 {skipped_dirs} 个不在允许范围内的目录")
    if symlink_count:
        limitations.append(f"{symlink_count} 个符号链接未跟随（避免循环与越界）")
    if hardlink_saved:
        limitations.append("硬链接按 inode 去重计算大小；文件计数仍按目录项计数")
    if error_total:
        limitations.append(f"{error_total} 个路径读取失败（权限/消失等），详见扫描错误")
    if dirs_capped:
        limitations.append(f"目录摘要超过 {max_dir_rows} 行，仅保留最大目录与深度 ≤1 的目录")

    return ScanResult(
        root=root,
        started_at=started_at,
        finished_at=iso_now(),
        depth=depth,
        max_entries=max_entries,
        time_budget=time_budget,
        entries_visited=budget.entries,
        truncated=budget.truncated,
        truncated_reason=budget.reason,
        disk=disk_summary(mount_table),
        dirs=dirs,
        categories=categories,
        mtime_buckets=buckets,
        large_files=large_files,
        symlink_count=symlink_count,
        special_count=special_count,
        hardlink_saved_bytes=hardlink_saved,
        errors=errors,
        limitations=limitations,
        host=hostname(),
        args={
            "depth": depth,
            "max_entries": max_entries,
            "time_budget": time_budget,
            "exclude": list(exclude),
            "one_filesystem": one_filesystem,
            "summary_depth": summary_depth,
            "summary_min_bytes": summary_min_bytes,
            "large_top": large_top,
            "min_large_size": min_large_size,
        },
    )


def inspect_path(
    guard: PathGuard,
    path: str,
    *,
    depth: int = 1,
    limit: int = 200,
    time_budget: float = 8.0,
    max_entries: int = 50_000,
    skip_dir: Callable[[str], bool] | None = None,
) -> list[InspectEntry]:
    path = normalize(path)
    decision = guard.check_read(path)
    if not decision.allowed:
        raise PathError(f"路径禁止访问: {decision.reason}")
    if not os.path.isdir(path):
        raise ScannerError(f"不是目录: {path}")
    # 多扫一层，才能给出直接子目录的部分大小
    result = scan_tree(
        guard,
        path,
        depth=max(0, depth) + 1,
        max_entries=max_entries,
        time_budget=time_budget,
        summary_depth=max(0, depth) + 1,
        summary_min_bytes=0,
        max_dir_rows=100_000,
        large_top=0,
        min_large_size=0,
        skip_dir=skip_dir,
    )
    entries: list[InspectEntry] = []
    for summary in result.dirs:
        if summary.depth == 1:
            entries.append(
                InspectEntry(
                    path=summary.path,
                    is_dir=True,
                    size=summary.total_bytes,
                    file_count=summary.file_count,
                    mtime=summary.newest_mtime,
                    protected=summary.protected,
                    partial=summary.partial,
                )
            )
    try:
        with os.scandir(path) as iterator:
            for entry in iterator:
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat_module.S_ISREG(entry_stat.st_mode):
                    entries.append(
                        InspectEntry(
                            path=entry.path,
                            is_dir=False,
                            size=entry_stat.st_size,
                            file_count=1,
                            mtime=entry_stat.st_mtime,
                            protected=guard.is_protected(entry.path),
                        )
                    )
    except OSError:
        pass
    entries.sort(key=lambda item: item.size, reverse=True)
    return entries[: max(1, limit)]


def find_large_files(
    guard: PathGuard,
    root: str,
    *,
    min_size: int,
    limit: int = 100,
    depth: int = 64,
    max_entries: int = 300_000,
    time_budget: float = 20.0,
    skip_dir: Callable[[str], bool] | None = None,
) -> list[FileRecord]:
    result = scan_tree(
        guard,
        root,
        depth=depth,
        max_entries=max_entries,
        time_budget=time_budget,
        summary_depth=0,
        summary_min_bytes=0,
        max_dir_rows=1,
        large_top=limit,
        min_large_size=min_size,
        skip_dir=skip_dir,
    )
    return result.large_files
