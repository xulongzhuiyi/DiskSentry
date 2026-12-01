from __future__ import annotations

import io
import json

from disksentry.mcp_server import McpServer
from disksentry.paths import PathGuard
from disksentry.scanner import scan_tree


def _scan(root):
    return scan_tree(
        PathGuard(),
        str(root),
        depth=5,
        summary_depth=5,
        summary_min_bytes=0,
        max_dir_rows=1000,
        large_top=20,
        min_large_size=0,
    )


def _config_file(tmp_path, logs):
    config = tmp_path / "rules.toml"
    config.write_text(
        "schema_version = 1\n\n"
        "[[rules]]\n"
        'id = "logs"\n'
        "enabled = false\n"
        f"root = '{logs}'\n"
        'include = ["*.log"]\n'
        "min_age_days = 30\n"
        "keep_newest = 0\n"
        "max_files = 10\n",
        encoding="utf-8",
    )
    return config


def _call(server: McpServer, name: str, arguments: dict | None = None) -> dict:
    response = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
    )
    assert response is not None
    return response["result"]


def _text(result: dict) -> str:
    return result["content"][0]["text"]


def test_initialize_and_tools_list(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    server = McpServer(
        storage, config_path=str(_config_file(tmp_path, logs)), allowed_roots=(str(logs),)
    )
    init = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18"},
        }
    )
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["name"] == "disksentry"

    listing = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {tool["name"] for tool in listing["result"]["tools"]}
    assert len(names) == 10
    for forbidden in ("execute_shell", "run_command", "delete_file", "write_file", "shell", "exec"):
        assert forbidden not in names


def test_protocol_fallback(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    server = McpServer(
        storage, config_path=str(_config_file(tmp_path, logs)), allowed_roots=(str(logs),)
    )
    init = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "1999-01-01"},
        }
    )
    assert init["result"]["protocolVersion"] == "2024-11-05"


def test_tools(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    storage.save_scan(_scan(logs))
    server = McpServer(
        storage,
        config_path=str(_config_file(tmp_path, logs)),
        allowed_roots=(str(logs),),
        max_calls=50,
    )

    assert not _call(server, "disk_summary")["isError"]
    top = _call(server, "directory_top", {"limit": 5})
    assert not top["isError"]
    assert str(logs) in _text(top)

    inspect = _call(server, "directory_inspect", {"path": str(logs), "depth": 1})
    assert not inspect["isError"]
    assert "old1.log" in _text(inspect)

    denied = _call(server, "directory_inspect", {"path": "/etc"})
    assert denied["isError"]

    large = _call(server, "find_large_files", {"root": str(logs), "min_size_bytes": 0})
    assert not large["isError"]

    candidates = _call(server, "cleanup_candidates", {"rule_id": "logs"})
    assert not candidates["isError"]
    assert "Dry-run" in _text(candidates)

    preview = _call(server, "cleanup_preview", {"rule_id": "logs"})
    assert not preview["isError"]
    assert "plan-" in _text(preview)

    history = _call(server, "cleanup_history")
    assert not history["isError"]
    assert "plan-" in _text(history)

    ai_report = _call(server, "generate_ai_report", {"format": "markdown"})
    assert not ai_report["isError"]
    assert "AI 分析摘要" in _text(ai_report)

    json_report = _call(server, "generate_ai_report", {"format": "json"})
    assert not json_report["isError"]
    json.loads(_text(json_report))


def test_offset_pagination(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    storage.save_scan(_scan(logs))
    server = McpServer(
        storage,
        config_path=str(_config_file(tmp_path, logs)),
        allowed_roots=(str(logs),),
    )
    first = _text(_call(server, "directory_top", {"limit": 1, "offset": 0}))
    second = _text(_call(server, "directory_top", {"limit": 1, "offset": 1}))
    assert first != second


def test_growth_report(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    storage.save_scan(_scan(logs))
    (logs / "old1.log").write_bytes(b"x" * 5000)
    storage.save_scan(_scan(logs))
    server = McpServer(
        storage, config_path=str(_config_file(tmp_path, logs)), allowed_roots=(str(logs),)
    )
    result = _call(server, "growth_report", {"limit": 5})
    assert not result["isError"]
    assert "快照比较" in _text(result)


def test_unknown_tool_and_method(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    server = McpServer(
        storage, config_path=str(_config_file(tmp_path, logs)), allowed_roots=(str(logs),)
    )
    unknown_tool = server.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "run_shell", "arguments": {}},
        }
    )
    assert unknown_tool["error"]["code"] == -32602
    unknown_method = server.handle({"jsonrpc": "2.0", "id": 2, "method": "nope", "params": {}})
    assert unknown_method["error"]["code"] == -32601


def test_call_budget(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    server = McpServer(
        storage,
        config_path=str(_config_file(tmp_path, logs)),
        allowed_roots=(str(logs),),
        max_calls=1,
    )
    assert not _call(server, "disk_summary")["isError"]
    assert _call(server, "disk_summary")["isError"]


def test_stdio_transport(storage, logs_tree, tmp_path):
    logs, _ = logs_tree
    server = McpServer(
        storage, config_path=str(_config_file(tmp_path, logs)), allowed_roots=(str(logs),)
    )
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26"},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "ping", "params": {}},
    ]
    payload = b"\n".join(json.dumps(message).encode("utf-8") for message in messages) + b"\n"
    output = io.BytesIO()
    server.serve(io.BytesIO(payload), output)
    responses = [json.loads(line) for line in output.getvalue().splitlines()]
    assert len(responses) == 3
    assert responses[0]["result"]["protocolVersion"] == "2025-03-26"
    assert responses[2]["result"] == {}
