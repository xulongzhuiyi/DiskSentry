from __future__ import annotations

import json
import shlex
import uuid

from django.conf import settings

from disksentry.paths import PathGuard
from disksentry.preview import build_plan
from disksentry.rules import RuleError, load_config
from disksentry.storage import Storage

from ..models import CleanupPlan, Server
from .scanning import ScanError, local_db_path, remote_exec


class PlanError(RuntimeError):
    pass


def rules_path(server: Server) -> str:
    if server.is_local:
        return str(settings.DISKSENTRY_RULES_PATH)
    return server.remote_config_path or f"{server.remote_project_path}/config/rules.toml"


def _remote_cli(server: Server, args: list[str]) -> str:
    base = [
        server.remote_python,
        "-m",
        "disksentry",
        "--quiet",
        "--db",
        server.remote_db_path,
        "--config",
        rules_path(server),
        *args,
    ]
    quoted = " ".join(shlex.quote(item) for item in base)
    return f"cd {shlex.quote(server.remote_project_path)} && PYTHONPATH=src {quoted}"


def rule_summary(server: Server) -> dict:
    if server.is_local:
        try:
            return load_config(rules_path(server), PathGuard()).summary()
        except RuleError as exc:
            raise PlanError(str(exc)) from exc
    try:
        output = remote_exec(server, _remote_cli(server, ["rules", "list", "--json"]))
    except ScanError as exc:
        raise PlanError(str(exc)) from exc
    try:
        summary = json.loads(output)
    except ValueError as exc:
        raise PlanError("远程规则输出不是 JSON") from exc
    if not isinstance(summary, dict):
        raise PlanError("远程规则输出格式不正确")
    return summary


def enabled_rule_ids(summary: dict) -> list[str]:
    return [
        str(item.get("id"))
        for item in summary.get("rules") or []
        if item.get("enabled") and item.get("id")
    ]


def _save_empty(server: Server, snapshot, trigger: str, note: str, error: str = "") -> CleanupPlan:
    return CleanupPlan.objects.create(
        server=server,
        snapshot=snapshot,
        plan_id="plan-empty-" + uuid.uuid4().hex[:10],
        trigger=trigger,
        status=CleanupPlan.Status.ERROR if error else CleanupPlan.Status.EMPTY,
        note=note,
        error=error,
        payload={},
    )


def create_plan(
    server: Server,
    *,
    snapshot=None,
    trigger: str = CleanupPlan.Trigger.MANUAL,
    rule_ids: list[str] | None = None,
    note: str = "",
) -> CleanupPlan:
    summary = rule_summary(server)
    known = {str(item.get("id")) for item in summary.get("rules") or []}
    selected = rule_ids if rule_ids is not None else enabled_rule_ids(summary)
    missing = [item for item in selected if item not in known]
    if missing:
        raise PlanError(f"规则不存在: {', '.join(missing)}")
    if not selected:
        return _save_empty(
            server,
            snapshot,
            trigger,
            note or "规则配置中没有启用的清理规则；请编辑 config/rules.toml 后重试。",
        )

    if server.is_local:
        try:
            ruleset = load_config(rules_path(server), PathGuard())
            storage = Storage(str(local_db_path(server)))
            try:
                plan, _ = build_plan(
                    ruleset,
                    selected,
                    PathGuard(),
                    storage,
                    note=note or "后台 Dry-run：仅生成计划，未触碰任何文件",
                )
                stored = storage.get_plan(plan.plan_id)
            finally:
                storage.close()
        except (RuleError, ValueError, OSError) as exc:
            raise PlanError(str(exc) or type(exc).__name__) from exc
    else:
        args = ["preview"]
        for rule_id in selected:
            args += ["--rule", rule_id]
        args += ["--note", note or "后台 Dry-run：仅生成计划，未触碰任何文件", "--json"]
        try:
            output = remote_exec(server, _remote_cli(server, args))
        except ScanError as exc:
            raise PlanError(str(exc)) from exc
        try:
            stored = json.loads(output)
        except ValueError as exc:
            raise PlanError("远程计划输出不是 JSON") from exc

    if not isinstance(stored, dict) or not stored.get("plan_id"):
        raise PlanError("计划输出缺少 plan_id")

    file_count = int(stored.get("file_count") or 0)
    return CleanupPlan.objects.create(
        server=server,
        snapshot=snapshot,
        plan_id=str(stored["plan_id"])[:64],
        trigger=trigger,
        status=CleanupPlan.Status.PENDING if file_count else CleanupPlan.Status.EMPTY,
        rule_version=str(stored.get("rule_version") or "")[:64],
        rules=list(stored.get("rules") or []),
        file_count=file_count,
        total_bytes=int(stored.get("total_bytes") or 0),
        risk=str(stored.get("risk") or "low")[:16],
        note=str(stored.get("note") or note)[:4000],
        payload=stored,
    )
