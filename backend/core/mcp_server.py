from __future__ import annotations

import json
import sys
from typing import Any

from disksentry.reports import md_table
from disksentry.util import human_bytes

from .models import Server

SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_CALLS = 60
MAX_TEXT = 100_000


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


TOOLS = [
    {
        "name": "list_servers",
        "description": "只读：列出 DiskSentry 管理的服务器及最近状态。",
        "inputSchema": _schema({}),
    },
    {
        "name": "server_summary",
        "description": "只读：返回某服务器最新扫描的磁盘、异常和目录 Top。",
        "inputSchema": _schema(
            {"server_id": {"type": "integer", "minimum": 1}},
            ["server_id"],
        ),
    },
    {
        "name": "server_anomalies",
        "description": "只读：返回某服务器最新扫描的异常列表。",
        "inputSchema": _schema(
            {
                "server_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
            },
            ["server_id"],
        ),
    },
    {
        "name": "scan_history",
        "description": "只读：返回某服务器的最近扫描快照摘要。",
        "inputSchema": _schema(
            {
                "server_id": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            },
            ["server_id"],
        ),
    },
    {
        "name": "latest_report",
        "description": "只读：返回某服务器最新扫描的完整 JSON 报告。",
        "inputSchema": _schema({"server_id": {"type": "integer", "minimum": 1}}, ["server_id"]),
    },
]

HANDLERS = {tool["name"]: f"tool_{tool['name']}" for tool in TOOLS}


class AdminMcpServer:
    def __init__(self) -> None:
        self.calls = 0
        self.max_calls = MAX_CALLS
        self.max_text = MAX_TEXT

    def serve(self, input_stream=None, output_stream=None) -> None:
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
    def _write(stream, payload: dict[str, Any]) -> None:
        stream.write(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        )
        stream.flush()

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
        if "id" not in message:
            return None
        request_id = message.get("id")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            params = {}
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": self._dispatch(method, params)}
        except McpError as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": exc.code, "message": exc.message},
            }
        except Exception as exc:  # noqa: BLE001
            print(f"disksentry admin mcp error: {type(exc).__name__}: {exc}", file=sys.stderr)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": "Internal error"},
            }

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            requested = str(params.get("protocolVersion", ""))
            protocol = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[-1]
            return {
                "protocolVersion": protocol,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "disksentry-admin", "version": "0.2.0"},
                "instructions": (
                    "DiskSentry 管理后台只读 MCP。可查看服务器、最新快照、异常和扫描历史；"
                    "不能扫描、删除、写入或执行 Shell。"
                ),
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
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
            handler_name = HANDLERS.get(name)
            if not handler_name:
                raise McpError(-32602, f"Unknown tool: {name}")
            self.calls += 1
            if self.calls > self.max_calls:
                return self._error("已达到单会话工具调用上限")
            try:
                text = getattr(self, handler_name)(arguments)
            except McpError:
                raise
            except Exception as exc:  # noqa: BLE001
                return self._error(str(exc) or type(exc).__name__)
            if len(text.encode("utf-8")) > self.max_text:
                text = (
                    text.encode("utf-8")[: self.max_text].decode("utf-8", errors="ignore")
                    + "\n\n> 已截断"
                )
            return {"content": [{"type": "text", "text": text}], "isError": False}
        raise McpError(-32601, f"Method not found: {method}")

    @staticmethod
    def _error(message: str) -> dict[str, Any]:
        return {"content": [{"type": "text", "text": f"ERROR: {message}"}], "isError": True}

    @staticmethod
    def _arg_int(
        args: dict[str, Any], name: str, *, default=None, minimum=None, maximum=None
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

    def _server(self, args: dict[str, Any]) -> Server:
        server_id = self._arg_int(args, "server_id", minimum=1)
        try:
            return Server.objects.get(pk=server_id)
        except Server.DoesNotExist as exc:
            raise McpError(-32602, f"服务器不存在: {server_id}") from exc

    def tool_list_servers(self, args: dict[str, Any]) -> str:
        rows = [
            [
                str(server.pk),
                server.name,
                server.connection_label,
                "启用" if server.enabled else "停用",
                server.last_status or "-",
                server.last_scan_at.isoformat(timespec="seconds") if server.last_scan_at else "-",
                str(server.active_alert_count),
            ]
            for server in Server.objects.all().order_by("name")
        ]
        return "## 服务器\n\n" + md_table(
            ["ID", "名称", "连接", "启用", "最近状态", "最近扫描", "未确认告警"], rows
        )

    def tool_server_summary(self, args: dict[str, Any]) -> str:
        server = self._server(args)
        snapshot = server.snapshots.order_by("-created_at").first()
        if not snapshot:
            return f"{server.name} 还没有扫描快照。"
        lines = [
            f"## {server.name} / {snapshot.root}",
            f"- 快照 #{snapshot.pk}，"
            f"{snapshot.created_at.isoformat(timespec='seconds')}，状态 {snapshot.status}",
            "",
            "### 磁盘",
            md_table(
                ["挂载点", "类型", "总量", "可用", "使用率"],
                [
                    [
                        str(item.get("mountpoint")),
                        str(item.get("fstype")),
                        human_bytes(item.get("total_bytes")),
                        human_bytes(item.get("avail_bytes")),
                        f"{item.get('used_pct', 0):.1f}%",
                    ]
                    for item in snapshot.disk
                ],
            ),
            "",
            "### 异常",
        ]
        if snapshot.anomalies:
            lines.append(
                md_table(
                    ["级别", "类型", "路径", "说明"],
                    [
                        [
                            str(item.get("severity")),
                            str(item.get("kind")),
                            str(item.get("path")),
                            str(item.get("detail")),
                        ]
                        for item in snapshot.anomalies[:20]
                    ],
                )
            )
        else:
            lines.append("无超过阈值的异常。")
        lines += [
            "",
            "### 目录 Top 10",
            md_table(
                ["路径", "大小", "文件数"],
                [
                    [
                        str(item.get("path")),
                        human_bytes(item.get("total_bytes")),
                        str(item.get("file_count")),
                    ]
                    for item in snapshot.top_dirs[:10]
                ],
            ),
        ]
        return "\n".join(lines)

    def tool_server_anomalies(self, args: dict[str, Any]) -> str:
        server = self._server(args)
        limit = self._arg_int(args, "limit", default=50, minimum=1, maximum=200)
        snapshot = server.snapshots.order_by("-created_at").first()
        if not snapshot:
            return f"{server.name} 还没有扫描快照。"
        if not snapshot.anomalies:
            return "无超过阈值的异常。"
        return md_table(
            ["级别", "类型", "路径", "说明"],
            [
                [
                    str(item.get("severity")),
                    str(item.get("kind")),
                    str(item.get("path")),
                    str(item.get("detail")),
                ]
                for item in snapshot.anomalies[:limit]
            ],
        )

    def tool_scan_history(self, args: dict[str, Any]) -> str:
        server = self._server(args)
        limit = self._arg_int(args, "limit", default=20, minimum=1, maximum=100)
        rows = [
            [
                str(item.pk),
                item.root,
                item.status,
                "是" if item.truncated else "否",
                str(item.anomaly_count),
                item.created_at.isoformat(timespec="seconds"),
            ]
            for item in server.snapshots.order_by("-created_at")[:limit]
        ]
        return md_table(["ID", "根", "状态", "截断", "异常数", "时间"], rows)

    def tool_latest_report(self, args: dict[str, Any]) -> str:
        server = self._server(args)
        snapshot = server.snapshots.order_by("-created_at").first()
        if not snapshot:
            return f"{server.name} 还没有扫描快照。"
        return json.dumps(
            {
                "server": server.name,
                "snapshot_id": snapshot.pk,
                "root": snapshot.root,
                "status": snapshot.status,
                "created_at": snapshot.created_at.isoformat(),
                "payload": snapshot.payload,
            },
            ensure_ascii=False,
            indent=2,
        )
