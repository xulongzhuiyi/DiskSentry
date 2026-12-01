from __future__ import annotations

import uuid

from .candidates import CandidateResult, collect_candidates
from .models import Candidate, Plan
from .paths import PathGuard
from .rules import RuleSet
from .storage import Storage
from .util import iso_now

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def _max_risk(risks: list[str]) -> str:
    if not risks:
        return "low"
    return max(risks, key=lambda risk: RISK_ORDER.get(risk, 0))


def build_plan(
    ruleset: RuleSet,
    rule_ids: list[str],
    guard: PathGuard,
    storage: Storage,
    *,
    now: float | None = None,
    max_entries: int = 200_000,
    time_budget: float = 30.0,
    note: str = "",
) -> tuple[Plan, list[CandidateResult]]:
    selected = []
    for rule_id in rule_ids:
        rule = ruleset.rule(rule_id)
        if rule is None:
            raise ValueError(f"规则不存在: {rule_id}")
        selected.append(rule)

    results: list[CandidateResult] = []
    items: list[Candidate] = []
    seen_paths: set[str] = set()
    roots: list[str] = []
    categories: dict[str, dict[str, int]] = {}
    for rule in selected:
        roots.append(rule.root)
        result = collect_candidates(
            rule, guard, now=now, max_entries=max_entries, time_budget=time_budget
        )
        results.append(result)
        for candidate in result.candidates:
            if candidate.path in seen_paths:
                continue
            seen_paths.add(candidate.path)
            items.append(candidate)
            stats = categories.setdefault(candidate.category, {"count": 0, "bytes": 0})
            stats["count"] += 1
            stats["bytes"] += candidate.size

    plan_id = "plan-" + uuid.uuid4().hex[:12]
    total_bytes = sum(item.size for item in items)
    mtimes = [item.mtime for item in items if item.mtime > 0]
    rule_version = ruleset.version_hash()
    plan = Plan(
        plan_id=plan_id,
        created_at=iso_now(),
        rule_version=rule_version,
        rules=[rule.id for rule in selected],
        file_count=len(items),
        total_bytes=total_bytes,
        earliest_mtime=min(mtimes) if mtimes else None,
        latest_mtime=max(mtimes) if mtimes else None,
        risk=_max_risk([item.risk for item in items]),
        category_totals=categories,
        roots=sorted(set(roots)),
        items=items,
        verification=[
            "执行前必须重新确认文件仍存在，且 inode/dev/size/mtime 与计划一致",
            f"执行前必须确认规则版本仍为 {rule_version}",
            "执行前必须再次通过保护路径校验（/www/cache/wpcache、/www/wwwroot、数据库、Binlog、HIDS、备份、证书、SSH/配置）",
            "符号链接、特殊文件、跨挂载点、权限不足或路径解析变化时必须拒绝",
            "当前版本不包含执行器；本计划仅供人工审阅，不产生任何删除、移动或修改",
        ],
        status="pending_approval",
        note=note or "Dry-run：仅生成计划，未触碰任何文件",
    )
    storage.save_rule_version(
        rule_version,
        ruleset.source,
        rule_version,
        str({"rules": [rule.id for rule in selected]}),
    )
    storage.save_plan(plan)
    storage.audit(
        actor="disksentry",
        action="cleanup_plan_created",
        detail={
            "plan_id": plan_id,
            "rules": plan.rules,
            "rule_version": rule_version,
            "file_count": plan.file_count,
            "total_bytes": plan.total_bytes,
            "risk": plan.risk,
            "dry_run": True,
        },
    )
    return plan, results


def plan_summary(plan: Plan) -> dict[str, object]:
    return {
        "plan_id": plan.plan_id,
        "created_at": plan.created_at,
        "rule_version": plan.rule_version,
        "rules": plan.rules,
        "file_count": plan.file_count,
        "total_bytes": plan.total_bytes,
        "earliest_mtime": plan.earliest_mtime,
        "latest_mtime": plan.latest_mtime,
        "risk": plan.risk,
        "category_totals": plan.category_totals,
        "roots": plan.roots,
        "status": plan.status,
        "note": plan.note,
        "verification": plan.verification,
        "dry_run": True,
    }
