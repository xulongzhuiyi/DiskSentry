from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, BinaryIO

from . import __version__
from .anomaly import detect, thresholds_from_config
from .candidates import collect_candidates
from .paths import PathError, PathGuard, is_within, normalize
from .preview import build_plan, plan_summary
from .reports import (
    compare_runs,
    md_table,
    render_ai_summary,
    render_compare_markdown,
    render_json,
)
from .rules import RuleError, load_config
from .sanitize import redact_path
from .scanner import ScannerError, disk_summary, find_large_files, inspect_path
from .storage import Storage
from .util import dumps, human_bytes, iso_from_ts, load_json

SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_ALLOWED_ROOTS = ("/var", "/www", "/tmp", "/opt", "/srv", "/home", "/data", "/mnt")
MAX_TEXT_BYTES = 100_000


class McpError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "disk_summary",
        "description": "只读：返回磁盘/挂载点容量与使用率。优先读取最新快照；没有快照时实时读取。",
        "inputSchema": _schema({}),
    },
    {
        "name": "directory_top",
        "description": "只读：返回最新快照中占用最大的目录排行，可按路径前缀过滤。",
        "inputSchema": _schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
                "path_prefix": {"type": "string", "description": "可选，绝对路径前缀"},
            }
        ),
    },
    {
        "name": "directory_inspect",
        "description": "只读：现场查看指定目录的直接子项与受控深度的部分大小；不读取文件内容。",
        "inputSchema": _schema(
            {
                "path": {"type": "string", "description": "绝对路径"},
                "depth": {"type": "integer", "minimum": 0, "maximum": 3, "default": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 100},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            },
            ["path"],
        ),
    },
    {
        "name": "find_large_files",
        "description": "只读：在允许根目录内查找大于阈值的文件，受时间与条目预算限制。",
        "inputSchema": _schema(
            {
                "root": {"type": "string", "description": "绝对路径，默认 /"},
                "min_size_bytes": {"type": "integer", "minimum": 0, "default": 104857600},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            }
        ),
    },
    {
        "name": "growth_report",
        "description": "只读：比较两次快照的目录/类型增长；默认当前最新与上一次。",
        "inputSchema": _schema(
            {
                "current_run_id": {"type": "integer", "minimum": 1},
                "baseline_run_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            }
        ),
    },
    {
        "name": "anomaly_report",
        "description": "只读：返回最新快照的磁盘阈值、目录增长、新增大目录、日志增长异常。",
        "inputSchema": _schema(
            {
                "run_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            }
        ),
    },
    {
        "name": "cleanup_candidates",
        "description": "只读：按规则收集清理候选（Dry-run），逐文件校验保护路径；不删除任何文件。",
        "inputSchema": _schema(
            {
                "rule_id": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            },
            ["rule_id"],
        ),
    },
    {
        "name": "cleanup_preview",
        "description": (
            "只读：生成唯一 Plan ID 的 Dry-run 清理计划并保存到本地 SQLite；不删除任何文件。"
        ),
        "inputSchema": _schema(
            {
                "rule_id": {"type": "string", "description": "规则 ID；多个用逗号分隔"},
                "note": {"type": "string"},
            },
            ["rule_id"],
        ),
    },
    {
        "name": "cleanup_history",
        "description": "只读：列出历史 Dry-run 计划（不包含任何执行记录，因为执行器未实现）。",
        "inputSchema": _schema(
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000, "default": 0},
            }
        ),
    },
    {
        "name": "generate_ai_report",
        "description": "只读：生成脱敏的小型 AI 分析摘要（Markdown 或 JSON），不含文件内容。",
        "inputSchema": _schema(
            {
                "run_id": {"type": "integer", "minimum": 1},
                "format": {"type": "string", "enum": ["markdown", "json"], "default": "markdown"},
            }
        ),
    },
]

TOOL_HANDLERS = {definition["name"]: f"tool_{definition['name']}" for definition in TOOL_DEFS}


class McpServer:
    def __init__(
        self,
        storage: Storage,
        *,
        config_path: str | None = None,
        allowed_roots: tuple[str, ...] | None = None,
        max_calls: int | None = None,
        call_seconds: float | None = None,
    ) -> None:
        self.storage = storage
        self.config_path = config_path
        self.guard = PathGuard()
        roots = allowed_roots
        if roots is None:
            env_roots = os.environ.get("DISKSENTRY_MCP_ALLOWED_ROOTS", "")
            if env_roots.strip():
                roots = tuple(
                    part.strip() for part in env_roots.replace(",", ":").split(":") if part.strip()
                )
        self.allowed_roots = tuple(normalize(root) for root in (roots or DEFAULT_ALLOWED_ROOTS))
        self.max_calls = max_calls or int(os.environ.get("DISKSENTRY_MCP_MAX_CALLS", "60"))
        self.call_seconds = call_seconds or float(
            os.environ.get("DISKSENTRY_MCP_CALL_SECONDS", "10")
        )
        self.max_text_bytes = MAX_TEXT_BYTES
        self.calls = 0
        self.deadline = time.monotonic() + self.call_seconds

    # ---- transport -------------------------------------------------

    def serve(
        self, input_stream: BinaryIO | None = None, output_stream: BinaryIO | None = None
    ) -> None:
        input_stream = input_stream or sys.stdin.buffer
        output_stream = output_stream or sys.stdout.buffer
        for raw in input_stream:
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                self._write(
                    output_stream,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "Parse error"},
                    },
                )
                continue
            response = self.handle(message)
            if response is not None:
                self._write(output_stream, response)

    @staticmethod
    def _write(output_stream: BinaryIO, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        output_stream.write(data + b"\n")
        output_stream.flush()

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            }
        method = message.get("method")
        if not isinstance(method, str):
            return {
                "jsonrpc": "2.0",
                "id": message.get("id"),
                "error": {"code": -32600, "message": "Invalid Request"},
            }
        is_notification = "id" not in message
        request_id = message.get("id")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            params = {}
        try:
            if is_notification:
                self._handle_notification(method, params)
                return None
            result = self._dispatch(method, params)
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except McpError as exc:
            if is_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": exc.code, "message": exc.message},
            }
        except Exception as exc:  # pragma: no cover - defensive
            print(f"disksentry mcp internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
            if is_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": "Internal error"},
            }

    def _handle_notification(self, method: str, params: dict[str, Any]) -> None:
        # notifications/initialized、cancelled、logging/setLevel 等无需响应
        return None

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            requested = str(params.get("protocolVersion", ""))
            protocol = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[-1]
            return {
                "protocolVersion": protocol,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "disksentry", "version": __version__},
                "instructions": (
                    "DiskSentry 是只读磁盘分析服务。只提供元数据统计、快照、异常、"
                    "Dry-run 清理计划；不能删除/移动/写入文件，不能执行 Shell，不能访问公网。"
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOL_DEFS}
        if method == "resources/list":
            return {"resources": []}
        if method == "prompts/list":
            return {"prompts": []}
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(name, str):
                raise McpError(-32602, "tools/call 缺少 name")
            if not isinstance(arguments, dict):
                raise McpError(-32602, "arguments 必须是对象")
            return self._call_tool(name, arguments)
        raise McpError(-32601, f"Method not found: {method}")

    # ---- tool dispatch ---------------------------------------------

    def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        handler_name = TOOL_HANDLERS.get(name)
        if not handler_name:
            raise McpError(-32602, f"Unknown tool: {name}")
        self.calls += 1
        if self.max_calls > 0 and self.calls > self.max_calls:
            return self._error_content(
                f"已达到单会话工具调用上限（{self.max_calls} 次）；请重新启动会话"
            )
        self.deadline = time.monotonic() + self.call_seconds
        handler = getattr(self, handler_name)
        try:
            text = handler(arguments)
        except (PathError, ScannerError, RuleError, ValueError, OSError) as exc:
            return self._error_content(str(exc))
        text = self._truncate(text)
        return {"content": [{"type": "text", "text": text}], "isError": False}

    def _error_content(self, message: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": f"ERROR: {message}"}], "isError": True}

    def _truncate(self, text: str) -> str:
        encoded = text.encode("utf-8")
        if len(encoded) <= self.max_text_bytes:
            return text
        clipped = encoded[: self.max_text_bytes].decode("utf-8", errors="ignore")
        return clipped + "\n\n> 结果已截断（超过 MCP 返回上限）。请缩小范围或分页。"

    def _remaining(self) -> float:
        return max(0.5, self.deadline - time.monotonic())

    def _arg_str(
        self, args: dict[str, Any], name: str, *, required: bool = True, default: str = ""
    ) -> str:
        value = args.get(name, default)
        if value is None or value == "":
            if required:
                raise McpError(-32602, f"缺少参数 {name}")
            return default
        if not isinstance(value, str):
            raise McpError(-32602, f"参数 {name} 必须是字符串")
        return value

    def _arg_int(
        self,
        args: dict[str, Any],
        name: str,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
        default: int | None = None,
    ) -> int:
        value = args.get(name, default)
        if value is None:
            raise McpError(-32602, f"缺少参数 {name}")
        if isinstance(value, bool) or not isinstance(value, int):
            raise McpError(-32602, f"参数 {name} 必须是整数")
        if minimum is not None and value < minimum:
            raise McpError(-32602, f"参数 {name} 不能小于 {minimum}")
        if maximum is not None and value > maximum:
            raise McpError(-32602, f"参数 {name} 不能大于 {maximum}")
        return value

    def _arg_int_opt(
        self,
        args: dict[str, Any],
        name: str,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
    ) -> int | None:
        if args.get(name) in (None, ""):
            return None
        return self._arg_int(args, name, minimum=minimum, maximum=maximum)

    def _check_path(self, path: str) -> str:
        decision = self.guard.check_mcp_path(path, self.allowed_roots)
        if not decision.allowed:
            raise PathError(f"路径被拒绝: {decision.reason}")
        return normalize(path)

    def _allowed_path(self, path: str) -> bool:
        return self.guard.check_mcp_path(path, self.allowed_roots).allowed

    # ---- tools -----------------------------------------------------

    def tool_disk_summary(self, args: dict[str, Any]) -> str:
        run = self.storage.latest_run()
        lines: list[str] = []
        if run:
            rows = self.storage.get_disk(int(run["id"]))
            lines.append(f"## 磁盘概览（快照 #{run['id']}，{run['started_at']}）")
            lines.append(f"根：`{run['root']}`")
        else:
            rows = [row.__dict__ for row in disk_summary()]
            lines.append("## 磁盘概览（实时；尚无快照）")
        lines.append("")
        lines.append(
            md_table(
                ["挂载点", "文件系统", "总量", "已用", "可用", "使用率"],
                [
                    [
                        f"`{row['mountpoint']}`",
                        row["fstype"],
                        human_bytes(row["total_bytes"]),
                        human_bytes(row["used_bytes"]),
                        human_bytes(row["avail_bytes"]),
                        f"{row['used_pct']:.1f}%",
                    ]
                    for row in rows
                ],
            )
        )
        return "\n".join(lines)

    def tool_directory_top(self, args: dict[str, Any]) -> str:
        limit = self._arg_int(args, "limit", minimum=1, maximum=100, default=20)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        prefix = self._arg_str(args, "path_prefix", required=False)
        run = self.storage.latest_run()
        if not run:
            return "尚无快照。请先运行 `disksentry scan`。"
        rows = self.storage.get_dirs(int(run["id"]), limit=5000)
        if prefix:
            prefix = normalize(prefix)
            rows = [row for row in rows if is_within(row["path"], prefix)]
        rows = [row for row in rows if self._allowed_path(row["path"])]
        rows = rows[offset : offset + limit]
        lines = [
            f"## 目录 Top {limit}（快照 #{run['id']}，根 `{run['root']}`）",
            "",
            md_table(
                ["路径", "大小", "文件数", "子目录", "标记"],
                [
                    [
                        f"`{row['path']}`",
                        human_bytes(row["total_bytes"]),
                        row["file_count"],
                        row["dir_count"],
                        ",".join(
                            filter(
                                None,
                                [
                                    "保护" if row["protected"] else "",
                                    "部分" if row["partial"] else "",
                                ],
                            )
                        )
                        or "-",
                    ]
                    for row in rows
                ],
            ),
        ]
        return "\n".join(lines)

    def tool_directory_inspect(self, args: dict[str, Any]) -> str:
        path = self._check_path(self._arg_str(args, "path"))
        depth = self._arg_int(args, "depth", minimum=0, maximum=3, default=1)
        limit = self._arg_int(args, "limit", minimum=1, maximum=200, default=100)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        entries = inspect_path(
            self.guard,
            path,
            depth=depth,
            limit=limit,
            time_budget=min(8.0, self._remaining()),
            skip_dir=lambda item: not self._allowed_path(item),
        )
        entries = [entry for entry in entries if self._allowed_path(entry.path)]
        entries = entries[offset : offset + limit]
        lines = [
            f"## 目录深入：`{path}`（depth={depth}，最多 {limit} 项）",
            "",
            md_table(
                ["路径", "类型", "大小", "文件数", "修改时间", "标记"],
                [
                    [
                        f"`{entry.path}`",
                        "目录" if entry.is_dir else "文件",
                        human_bytes(entry.size),
                        entry.file_count,
                        iso_from_ts(entry.mtime) or "-",
                        "保护" if entry.protected else "-",
                    ]
                    for entry in entries
                ],
            ),
            "",
            "> 大小为受控深度的部分统计；未读取文件内容。",
        ]
        return "\n".join(lines)

    def tool_find_large_files(self, args: dict[str, Any]) -> str:
        root = self._check_path(self._arg_str(args, "root", required=False, default="/"))
        min_size = self._arg_int(args, "min_size_bytes", minimum=0, default=100 * 1024**2)
        limit = self._arg_int(args, "limit", minimum=1, maximum=200, default=50)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        files = find_large_files(
            self.guard,
            root,
            min_size=min_size,
            limit=limit,
            time_budget=min(8.0, self._remaining()),
            skip_dir=lambda item: not self._allowed_path(item),
        )
        files = [item for item in files if self._allowed_path(item.path)]
        files = files[offset : offset + limit]
        lines = [
            f"## 大文件：`{root}`，≥ {human_bytes(min_size)}，Top {limit}",
            "",
            md_table(
                ["路径", "大小", "类型", "修改时间"],
                [
                    [
                        f"`{item.path}`",
                        human_bytes(item.size),
                        item.category,
                        iso_from_ts(item.mtime) or "-",
                    ]
                    for item in files
                ],
            ),
            "",
            "> 受时间与条目预算限制；未读取文件内容。",
        ]
        return "\n".join(lines)

    def tool_growth_report(self, args: dict[str, Any]) -> str:
        current_id = self._arg_int_opt(args, "current_run_id", minimum=1)
        baseline_id = self._arg_int_opt(args, "baseline_run_id", minimum=1)
        limit = self._arg_int(args, "limit", minimum=1, maximum=100, default=20)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        if current_id is None:
            latest = self.storage.latest_run()
            if not latest:
                return "尚无快照。请先运行 `disksentry scan`。"
            current_id = int(latest["id"])
            current_root = latest["root"]
        else:
            current_run = self.storage.get_run(current_id)
            if not current_run:
                return f"快照不存在: {current_id}"
            current_root = current_run["root"]
        if baseline_id is None:
            previous = self.storage.previous_run(current_id, root=current_root)
            if not previous:
                return "同一根路径只有一个快照，无法比较。请先再运行一次 `disksentry scan`。"
            baseline_id = int(previous["id"])
        data = compare_runs(self.storage, current_id, baseline_id, limit=limit)
        data["dir_changes"] = [
            item for item in data["dir_changes"] if self._allowed_path(item["path"])
        ]
        data["dir_removed"] = [
            item for item in data["dir_removed"] if self._allowed_path(item["path"])
        ]
        data["dir_changes"] = data["dir_changes"][offset : offset + limit]
        data["dir_removed"] = data["dir_removed"][offset : offset + limit]
        return render_compare_markdown(data)

    def tool_anomaly_report(self, args: dict[str, Any]) -> str:
        run_id = self._arg_int_opt(args, "run_id", minimum=1)
        limit = self._arg_int(args, "limit", minimum=1, maximum=200, default=50)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        if run_id is None:
            latest = self.storage.latest_run()
            if not latest:
                return "尚无快照。请先运行 `disksentry scan`。"
            run_id = int(latest["id"])
        try:
            ruleset = load_config(self.config_path, self.guard)
            thresholds = thresholds_from_config(ruleset.raw)
        except RuleError:
            thresholds = thresholds_from_config(None)
        anomalies = detect(self.storage, run_id, thresholds=thresholds)
        anomalies = [
            item
            for item in anomalies
            if item.kind == "disk_threshold" or self._allowed_path(item.path)
        ]
        anomalies = anomalies[offset : offset + limit]
        lines = [f"## 异常报告（快照 #{run_id}）", ""]
        if not anomalies:
            lines.append("未发现超过当前阈值的异常。")
        else:
            lines.append(
                md_table(
                    ["级别", "类型", "路径", "说明"],
                    [
                        [item.severity, item.kind, f"`{item.path}`", item.detail]
                        for item in anomalies
                    ],
                )
            )
        return "\n".join(lines)

    def tool_cleanup_candidates(self, args: dict[str, Any]) -> str:
        rule_id = self._arg_str(args, "rule_id")
        limit = self._arg_int(args, "limit", minimum=1, maximum=200, default=50)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        ruleset = load_config(self.config_path, self.guard)
        rule = ruleset.rule(rule_id)
        if rule is None:
            raise ValueError(f"规则不存在: {rule_id}")
        self._check_path(rule.root)
        result = collect_candidates(rule, self.guard, time_budget=min(20.0, self._remaining()))
        result.candidates = [item for item in result.candidates if self._allowed_path(item.path)]
        total_candidates = len(result.candidates)
        total_bytes = result.total_bytes
        result.candidates = result.candidates[offset : offset + limit]
        lines = [
            f"## 清理候选（Dry-run）：规则 `{rule.id}`",
            f"- 规则状态：{'启用' if rule.enabled else '禁用'}；"
            f"风险：{rule.risk}；根：`{rule.root}`",
            f"- 扫描文件 {result.scanned_files}，命中 {result.matched_files}，"
            f"候选 {total_candidates}（{human_bytes(total_bytes)}），"
            f"保留策略排除 {result.kept_by_retention}",
        ]
        if result.truncated:
            lines.append(f"- **截断**：{result.truncated_reason}")
        lines.append("")
        lines.append(
            md_table(
                ["路径", "大小", "修改时间", "类型", "风险"],
                [
                    [
                        f"`{item.path}`",
                        human_bytes(item.size),
                        iso_from_ts(item.mtime) or "-",
                        item.category,
                        item.risk,
                    ]
                    for item in result.candidates
                ],
            )
        )
        if result.skipped:
            lines.append("")
            lines.append("跳过的路径（前 20 条）：")
            for item in result.skipped[:20]:
                lines.append(f"- `{item['path']}`：{item['reason']}")
        lines.append("")
        lines.append("> 仅生成候选，未删除任何文件。")
        return "\n".join(lines)

    def tool_cleanup_preview(self, args: dict[str, Any]) -> str:
        rule_ids = [
            part.strip() for part in self._arg_str(args, "rule_id").split(",") if part.strip()
        ]
        note = self._arg_str(args, "note", required=False)
        if not rule_ids:
            raise ValueError("rule_id 不能为空")
        ruleset = load_config(self.config_path, self.guard)
        for rule_id in rule_ids:
            rule = ruleset.rule(rule_id)
            if rule is None:
                raise ValueError(f"规则不存在: {rule_id}")
            self._check_path(rule.root)
        plan, results = build_plan(
            ruleset,
            rule_ids,
            self.guard,
            self.storage,
            time_budget=min(20.0, self._remaining()),
            note=note or "MCP Dry-run：仅生成计划，未触碰任何文件",
        )
        summary = plan_summary(plan)
        lines = [
            "## 清理计划（Dry-run，不执行）",
            "",
            "```json",
            dumps(summary),
            "```",
            "",
            "候选文件（前 20 条）：",
            "",
            md_table(
                ["路径", "大小", "修改时间", "风险"],
                [
                    [
                        f"`{item.path}`",
                        human_bytes(item.size),
                        iso_from_ts(item.mtime) or "-",
                        item.risk,
                    ]
                    for item in plan.items[:20]
                ],
            ),
            "",
            "> 计划已保存到本地 SQLite；当前版本没有执行器。",
        ]
        for result in results:
            if result.truncated:
                lines.append(f"> 规则 `{result.rule.id}` 结果被截断：{result.truncated_reason}")
        return "\n".join(lines)

    def tool_cleanup_history(self, args: dict[str, Any]) -> str:
        limit = self._arg_int(args, "limit", minimum=1, maximum=100, default=20)
        offset = self._arg_int(args, "offset", minimum=0, maximum=10000, default=0)
        plans = self.storage.list_plans(limit + offset)[offset : offset + limit]
        lines = ["## 清理计划历史（全部为 Dry-run）", ""]
        if not plans:
            lines.append("暂无计划。")
            return "\n".join(lines)
        lines.append(
            md_table(
                ["Plan ID", "创建时间", "规则", "文件数", "预计释放", "风险", "状态"],
                [
                    [
                        f"`{item['plan_id']}`",
                        item["created_at"],
                        ",".join(load_json(item["rules"], [])),
                        item["file_count"],
                        human_bytes(item["total_bytes"]),
                        item["risk"],
                        item["status"],
                    ]
                    for item in plans
                ],
            )
        )
        return "\n".join(lines)

    def tool_generate_ai_report(self, args: dict[str, Any]) -> str:
        run_id = self._arg_int_opt(args, "run_id", minimum=1)
        fmt = self._arg_str(args, "format", required=False, default="markdown")
        if fmt not in {"markdown", "json"}:
            raise McpError(-32602, "format 必须是 markdown 或 json")
        if run_id is None:
            latest = self.storage.latest_run()
            if not latest:
                return "尚无快照。请先运行 `disksentry scan`。"
            run_id = int(latest["id"])
        if fmt == "json":
            return dumps(_redact_json(render_json(self.storage, run_id)))
        return render_ai_summary(self.storage, run_id, redact=True)


def _redact_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _redact_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_json(item) for item in value]
    if isinstance(value, str) and value.startswith("/"):
        return redact_path(value)
    return value
