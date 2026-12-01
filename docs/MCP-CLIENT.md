# MCP 接入（Claude Desktop，只读）

## 设计

- `disksentry mcp` 使用 **stdio** JSON-RPC，不监听端口、不开放公网。
- Claude Desktop 在 macOS 上通过 `ssh` 启动服务器端进程，stdin/stdout 由 SSH 转发；服务器上不需要常驻 MCP 服务。
- 工具固定为 10 个只读工具；没有 Shell、写入、删除。
- 路径白名单、调用次数、单次时间、返回字节数均有上限。

```text
Claude Desktop (macOS)
  └─ ssh user@server "python3 -m disksentry mcp ..."   （stdio）
       └─ disksentry mcp ──► SQLite 快照 / 只读扫描
```

## 1. 服务器准备（只读）

```bash
# 假设项目放在 /opt/disksentry，使用低权限用户运行
cd /opt/disksentry
PYTHONPATH=src python3 -m disksentry --version

# 先做一次只读扫描，生成快照
PYTHONPATH=src python3 -m disksentry --db /home/<user>/.local/share/disksentry/disksentry.db \
  scan --root / --depth 2 --time-budget 120
```

不要用 root 运行 MCP；扫描只需要读取元数据的权限。

## 2. Claude Desktop 配置

macOS 配置文件：`~/Library/Application Support/Claude/claude_desktop_config.json`。

> 如果 Claude Desktop 进程带 `--user-data-dir=.../Claude-3p`，实际读取的是 `~/Library/Application Support/Claude-3p/claude_desktop_config.json`。两套 profile 的配置互不影响；以运行中进程的 `--user-data-dir` 为准。修改后需完全退出（Cmd+Q）并重启。
>
> 本地 stdio MCP 服务器通常出现在 `Settings → Developer`（Local MCP servers）或聊天输入框的工具菜单中；`Settings → Connectors` 主要列远程连接器。

示例（把 `<...>` 换成真实值；**不要把私钥内容写进配置**）：

```json
{
  "mcpServers": {
    "disksentry": {
      "command": "ssh",
      "args": [
        "-p", "<ssh-port>",
        "-i", "<ssh-key-path>",
        "-o", "BatchMode=yes",
        "-o", "ServerAliveInterval=30",
        "<user>@<server-host>",
        "PYTHONPATH=/opt/disksentry/src python3 -m disksentry mcp --db /home/<user>/.local/share/disksentry/disksentry.db --config /opt/disksentry/config/rules.toml"
      ]
    }
  }
}
```

也可以直接在 Claude Code 的 MCP 配置中注册同样的 `command`/`args`。

### 2.1 后台只读 MCP（Django ORM）

后台 MCP 用本机 Django 数据库查询服务器、快照、告警和计划，不需要 SSH 到单台服务器：

```json
{
  "mcpServers": {
    "disksentry-admin": {
      "command": "/Users/xulong/Work/Website/DiskSentry/.venv/bin/python",
      "args": [
        "/Users/xulong/Work/Website/DiskSentry/backend/manage.py",
        "mcp_server"
      ]
    }
  }
}
```

工具：`list_servers`、`server_summary`、`server_anomalies`、`scan_history`、`latest_report`。全部只读，无 Shell/写入/删除。修改配置后需重启 Claude Desktop。

## 3. 可用工具

| 工具 | 作用 |
| --- | --- |
| `disk_summary` | 磁盘/挂载点容量与使用率 |
| `directory_top` | 最新快照的目录占用排行 |
| `directory_inspect` | 现场查看指定目录（深度 ≤3） |
| `find_large_files` | 查找大文件 |
| `growth_report` | 两次快照的目录/类型增长 |
| `anomaly_report` | 磁盘阈值、目录增长、新增大目录、日志增长 |
| `cleanup_candidates` | 按规则收集 Dry-run 候选 |
| `cleanup_preview` | 生成 Plan ID（不执行） |
| `cleanup_history` | 历史 Dry-run 计划 |
| `generate_ai_report` | 脱敏 AI 摘要（Markdown/JSON） |

## 4. 安全边界

- 默认允许根：`/var`、`/www`、`/tmp`、`/opt`、`/srv`、`/home`、`/data`、`/mnt`。
- 默认拒绝：`/etc`、`/root`、`/boot`、`/usr`、`/lib*`、`/bin`、`/sbin`、`/proc`、`/sys`、`/dev`、`/run`、`/var/lib`。
- `/www/cache/wpcache` 可只读统计，但不会出现在清理候选。
- 单会话默认最多 60 次工具调用、单次 10 秒、返回最多 100 KB。
- 需要调整允许根时设置 `DISKSENTRY_MCP_ALLOWED_ROOTS`（冒号分隔），但保护路径仍只读。

## 5. 排障

| 现象 | 检查 |
| --- | --- |
| Claude 看不到工具 | `ssh` 命令是否能手动执行；`PYTHONPATH` 是否正确；Python 是否 ≥3.11 |
| 工具返回 `路径被拒绝` | 路径不在允许根，或命中默认拒绝目录 |
| 工具返回 `尚无快照` | 先在服务器执行 `disksentry scan` |
| 结果被截断 | 缩小 `limit`/`depth` 或分页 |
| MCP 启动失败 | 查看 Claude Desktop 的 MCP 日志；stderr 会打印启动横幅与内部错误 |

## 6. 验证状态

- CLI MCP：本机已用模拟 stdio 消息验证 `initialize`、`tools/list`、`tools/call`。
- 后台 MCP：已用真实 stdio 子进程验证 `initialize`、`tools/list`、`tools/call`（`list_servers`、`server_summary`），协议 `2025-06-18`，退出码 0。
- Claude Desktop 端到端：已在 `Claude-3p` 配置中加载 `disksentry-admin`，实测 `list_servers` 返回两台服务器（本机演示、测试服务器 139.196.139.148）。
