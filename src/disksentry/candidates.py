from __future__ import annotations

import os
import stat as stat_module
import time
from dataclasses import dataclass, field

from .models import Candidate, Rule
from .paths import PathGuard, normalize
from .scanner import matches_any
from .util import file_category, human_bytes

MAX_SKIPPED_RECORDS = 500
RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


@dataclass
class CandidateResult:
    rule: Rule
    candidates: list[Candidate] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    scanned_files: int = 0
    matched_files: int = 0
    kept_by_retention: int = 0
    truncated: bool = False
    truncated_reason: str | None = None
    total_bytes: int = 0


def _bump_risk(risk: str, levels: int = 1) -> str:
    order = ["low", "medium", "high"]
    index = min(len(order) - 1, RISK_ORDER.get(risk, 0) + levels)
    return order[index]


def _candidate_risk(rule: Rule, category: str, size: int) -> str:
    risk = rule.risk
    if category in {"data", "binary"}:
        return "high"
    if size >= 1024**3:
        risk = _bump_risk(risk)
    return risk


def _skip(result: CandidateResult, path: str, reason: str) -> None:
    if len(result.skipped) < MAX_SKIPPED_RECORDS:
        result.skipped.append({"path": path, "reason": reason})


def collect_candidates(
    rule: Rule,
    guard: PathGuard,
    *,
    now: float | None = None,
    max_entries: int = 200_000,
    time_budget: float = 30.0,
) -> CandidateResult:
    result = CandidateResult(rule=rule)
    root = normalize(rule.root)
    decision = guard.check_bulk_root(root)
    if not decision.allowed:
        result.truncated = True
        result.truncated_reason = f"rule_root_rejected: {decision.reason}"
        return result
    if not os.path.isdir(root):
        result.truncated = True
        result.truncated_reason = "root_missing"
        return result
    now = now if now is not None else time.time()
    deadline = time.monotonic() + time_budget if time_budget > 0 else None
    root_dev = os.stat(root).st_dev
    entries = 0
    stack: list[tuple[str, str]] = [(root, "")]
    matched: list[tuple[Candidate, str]] = []

    while stack:
        directory, relative = stack.pop()
        if deadline is not None and time.monotonic() >= deadline:
            result.truncated = True
            result.truncated_reason = "time_budget"
            break
        try:
            iterator = os.scandir(directory)
        except OSError as exc:
            _skip(result, directory, f"read_error: {type(exc).__name__}")
            continue
        with iterator:
            for entry in iterator:
                entries += 1
                if max_entries > 0 and entries >= max_entries:
                    result.truncated = True
                    result.truncated_reason = "max_entries"
                    break
                entry_relative = f"{relative}/{entry.name}" if relative else entry.name
                if matches_any(entry_relative, rule.exclude):
                    continue
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    _skip(result, entry.path, f"stat_error: {type(exc).__name__}")
                    continue
                mode = entry_stat.st_mode
                if stat_module.S_ISLNK(mode):
                    continue
                if stat_module.S_ISDIR(mode):
                    if guard.is_protected(entry.path):
                        _skip(result, entry.path, "protected_directory")
                        continue
                    stack.append((entry.path, entry_relative))
                    continue
                if not stat_module.S_ISREG(mode):
                    _skip(result, entry.path, "special_file")
                    continue
                result.scanned_files += 1
                if not matches_any(entry_relative, rule.include):
                    continue
                if rule.min_size_bytes and entry_stat.st_size < rule.min_size_bytes:
                    continue
                if rule.max_size_bytes and entry_stat.st_size > rule.max_size_bytes:
                    continue
                if entry_stat.st_dev != root_dev:
                    _skip(result, entry.path, "cross_mount")
                    continue
                cleanup = guard.check_cleanup(entry.path)
                if not cleanup.allowed:
                    _skip(result, entry.path, f"protected: {cleanup.reason}")
                    continue
                if entry_stat.st_mtime <= 0:
                    _skip(result, entry.path, "unknown_mtime")
                    continue
                candidate = Candidate(
                    path=entry.path,
                    size=entry_stat.st_size,
                    mtime=entry_stat.st_mtime,
                    category=file_category(entry.name),
                    rule_id=rule.id,
                    risk=_candidate_risk(rule, file_category(entry.name), entry_stat.st_size),
                    reason="",
                    dev=entry_stat.st_dev,
                    ino=entry_stat.st_ino,
                )
                matched.append((candidate, entry_relative))
        if result.truncated:
            break

    result.matched_files = len(matched)

    # 保留策略：每组最新 N 个永远不作为候选。
    if rule.keep_newest > 0:
        groups: dict[str, list[tuple[Candidate, str]]] = {}
        for candidate, relative in matched:
            key = os.path.dirname(candidate.path) if rule.group_by == "directory" else ""
            groups.setdefault(key, []).append((candidate, relative))
        allowed: list[tuple[Candidate, str]] = []
        for items in groups.values():
            items.sort(key=lambda item: item[0].mtime, reverse=True)
            result.kept_by_retention += min(rule.keep_newest, len(items))
            allowed.extend(items[rule.keep_newest :])
        matched = allowed

    # 年龄过滤
    aged: list[tuple[Candidate, str]] = []
    for candidate, relative in matched:
        age_days = (now - candidate.mtime) / 86400.0
        if age_days < rule.min_age_days:
            continue
        candidate.reason = (
            f"rule={rule.id}; age={age_days:.1f}d≥{rule.min_age_days}d; "
            f"size={human_bytes(candidate.size)}; include={relative}"
        )
        aged.append((candidate, relative))

    # 数量上限：按最旧优先保留，其余记录跳过原因
    aged.sort(key=lambda item: item[0].mtime)
    if rule.max_files > 0 and len(aged) > rule.max_files:
        for candidate, _ in aged[rule.max_files :]:
            _skip(result, candidate.path, "max_files_cap")
        aged = aged[: rule.max_files]

    result.candidates = [candidate for candidate, _ in aged]
    result.total_bytes = sum(candidate.size for candidate in result.candidates)
    return result


def candidates_to_dict(candidate: Candidate) -> dict[str, object]:
    return {
        "path": candidate.path,
        "size": candidate.size,
        "mtime": candidate.mtime,
        "category": candidate.category,
        "rule_id": candidate.rule_id,
        "risk": candidate.risk,
        "reason": candidate.reason,
        "dev": candidate.dev,
        "ino": candidate.ino,
    }
