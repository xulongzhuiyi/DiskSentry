from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Rule
from .paths import PathError, PathGuard, normalize
from .util import canonical_json, sha256_text

RULE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
VALID_RISKS = {"low", "medium", "high"}
VALID_GROUPS = {"directory", "none"}


class RuleError(ValueError):
    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or [message]


@dataclass
class RuleSet:
    source: str
    schema_version: int
    anomaly: dict[str, Any]
    rules: list[Rule]
    raw: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def rule(self, rule_id: str) -> Rule | None:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None

    def enabled_rules(self) -> list[Rule]:
        return [rule for rule in self.rules if rule.enabled]

    def version_hash(self) -> str:
        return sha256_text(canonical_json(self.raw))

    def summary(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "schema_version": self.schema_version,
            "version": self.version_hash(),
            "rules": [
                {
                    "id": rule.id,
                    "enabled": rule.enabled,
                    "root": rule.root,
                    "risk": rule.risk,
                    "frequency": rule.frequency,
                }
                for rule in self.rules
            ],
            "warnings": self.warnings,
        }


def default_config_path() -> str:
    override = os.environ.get("DISKSENTRY_CONFIG")
    if override:
        return os.path.expanduser(override)
    project_root = Path(__file__).resolve().parents[2]
    candidate = project_root / "config" / "rules.toml"
    if candidate.exists():
        return str(candidate)
    return os.path.join(os.getcwd(), "config", "rules.toml")


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _as_int(value: Any, default: int, name: str, errors: list[str], rule_id: str) -> int:
    if value is None:
        return default
    try:
        result = int(value)
    except (TypeError, ValueError):
        errors.append(f"规则 {rule_id}: {name} 必须是整数")
        return default
    if result < 0:
        errors.append(f"规则 {rule_id}: {name} 不能为负")
        return default
    return result


def _parse_rule(raw: dict[str, Any], index: int, errors: list[str]) -> Rule | None:
    rule_id = str(raw.get("id", "")).strip()
    if not rule_id:
        errors.append(f"规则 #{index + 1}: 缺少 id")
        return None
    if not RULE_ID_RE.match(rule_id):
        errors.append(f"规则 {rule_id}: id 只能包含小写字母、数字、短横线，长度 2-63")
    root_value = raw.get("root")
    if not root_value:
        errors.append(f"规则 {rule_id}: 缺少 root")
        return None
    try:
        root = normalize(str(root_value))
    except PathError as exc:
        errors.append(f"规则 {rule_id}: root 非法: {exc}")
        return None

    include = raw.get("include")
    if not isinstance(include, list) or not include:
        errors.append(f"规则 {rule_id}: include 必须是非空数组")
        include = []
    exclude = raw.get("exclude") or []
    if not isinstance(exclude, list):
        errors.append(f"规则 {rule_id}: exclude 必须是数组")
        exclude = []

    risk = str(raw.get("risk", "low")).lower()
    if risk not in VALID_RISKS:
        errors.append(f"规则 {rule_id}: risk 必须是 low/medium/high")
        risk = "low"
    group_by = str(raw.get("group_by", "directory")).lower()
    if group_by not in VALID_GROUPS:
        errors.append(f"规则 {rule_id}: group_by 必须是 directory 或 none")
        group_by = "directory"

    return Rule(
        id=rule_id,
        enabled=_as_bool(raw.get("enabled", False)),
        description=str(raw.get("description", "")),
        root=root,
        include=tuple(str(item) for item in include),
        exclude=tuple(str(item) for item in exclude),
        min_age_days=_as_int(raw.get("min_age_days"), 30, "min_age_days", errors, rule_id),
        min_size_bytes=_as_int(raw.get("min_size_bytes"), 0, "min_size_bytes", errors, rule_id),
        max_size_bytes=_as_int(raw.get("max_size_bytes"), 0, "max_size_bytes", errors, rule_id),
        keep_newest=_as_int(raw.get("keep_newest"), 0, "keep_newest", errors, rule_id),
        max_files=_as_int(raw.get("max_files"), 500, "max_files", errors, rule_id),
        group_by=group_by,
        risk=risk,
        frequency=str(raw.get("frequency", "manual")),
    )


def parse_config(
    data: dict[str, Any], source: str = "<inline>", guard: PathGuard | None = None
) -> RuleSet:
    errors: list[str] = []
    warnings: list[str] = []
    schema_version = int(data.get("schema_version", 1))
    if schema_version != 1:
        errors.append(f"不支持的 schema_version: {schema_version}")
    anomaly = data.get("anomaly", {})
    if not isinstance(anomaly, dict):
        errors.append("anomaly 必须是表")
        anomaly = {}
    raw_rules = data.get("rules", [])
    if not isinstance(raw_rules, list):
        errors.append("rules 必须是数组")
        raw_rules = []
    rules: list[Rule] = []
    for index, raw in enumerate(raw_rules):
        if not isinstance(raw, dict):
            errors.append(f"规则 #{index + 1}: 必须是表")
            continue
        rule = _parse_rule(raw, index, errors)
        if rule is not None:
            rules.append(rule)

    seen: set[str] = set()
    for rule in rules:
        if rule.id in seen:
            errors.append(f"规则 id 重复: {rule.id}")
        seen.add(rule.id)
        if not rule.include:
            errors.append(f"规则 {rule.id}: 必须至少一个 include")
        if guard is not None:
            decision = guard.check_bulk_root(rule.root)
            if not decision.allowed:
                errors.append(f"规则 {rule.id}: root {rule.root} 被拒绝: {decision.reason}")
            if rule.enabled and not os.path.isdir(rule.root):
                errors.append(f"规则 {rule.id}: 已启用但 root 不存在或不是目录: {rule.root}")
            elif not rule.enabled and not os.path.isdir(rule.root):
                warnings.append(f"规则 {rule.id}: root 当前不存在（已禁用，暂不报错）: {rule.root}")

    if errors:
        raise RuleError("规则校验失败", errors)
    return RuleSet(
        source=source,
        schema_version=schema_version,
        anomaly=anomaly,
        rules=rules,
        raw=data,
        warnings=warnings,
    )


def load_config(path: str | None = None, guard: PathGuard | None = None) -> RuleSet:
    config_path = path or default_config_path()
    if not os.path.exists(config_path):
        raise RuleError(f"规则配置不存在: {config_path}")
    try:
        with open(config_path, "rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise RuleError(f"无法读取规则配置 {config_path}: {exc}") from exc
    return parse_config(data, source=config_path, guard=guard)
