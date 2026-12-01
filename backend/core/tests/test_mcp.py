from __future__ import annotations

import json

import pytest

from core.mcp_server import AdminMcpServer
from core.models import Server


def _call(server: AdminMcpServer, method: str, params: dict | None = None) -> dict:
    response = server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
    assert response is not None
    return response


@pytest.mark.django_db
def test_admin_mcp_initialize_and_tools():
    server = AdminMcpServer()
    init = _call(server, "initialize", {"protocolVersion": "2025-06-18"})
    assert init["result"]["serverInfo"]["name"] == "disksentry-admin"
    tools = _call(server, "tools/list")["result"]["tools"]
    names = {tool["name"] for tool in tools}
    assert names == {
        "list_servers",
        "server_summary",
        "server_anomalies",
        "scan_history",
        "latest_report",
    }
    for forbidden in ("execute_shell", "delete", "write_file", "scan_now"):
        assert forbidden not in names


@pytest.mark.django_db
def test_admin_mcp_read_only_calls():
    Server.objects.create(name="mcp-srv", is_local=True)
    server = AdminMcpServer()
    result = _call(
        server,
        "tools/call",
        {"name": "list_servers", "arguments": {}},
    )["result"]
    assert result["isError"] is False
    assert "mcp-srv" in result["content"][0]["text"]
    text = json.dumps(result, ensure_ascii=False)
    assert "execute_shell" not in text
