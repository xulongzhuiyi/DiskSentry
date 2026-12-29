# DiskSentry 管理后台（Django MVP）

> 版本：0.2.0 MVP
> 技术基线：Django 5.2 LTS + Django Admin + django-unfold + Django Ninja + Django Templates + SQLite
> 原则：只读扫描、告警、Dry-run；**没有执行器，不会自动删除**。

## 1. 目标与非目标

### 目标

- 在一个网页里管理多台服务器、扫描频率、阈值、处理策略、通知和 AI 设置。
- 手动或定时触发只读扫描；保存快照；展示磁盘、目录、异常。
- 提供只读 API 和只读 MCP，供 AI 查询。
- 所有关键规则由程序确定性执行，AI 不能直接删除或执行 Shell。

### 非目标

- 不替代宝塔/系统管理面板。
- 不实现自动删除/执行器（需 Stage 6 单独设计与批准）。
- 不引入 Docker、Redis、Celery、React/Vue。
- 不把 AI Key、SSH 私钥或密码写入数据库/页面/日志。

## 2. 结构

```text
backend/
├── manage.py
├── config/                 # Django settings/urls/wsgi/asgi
├── core/
│   ├── models.py           # 服务器、计划、阈值、策略、AI/通知、快照、任务、告警、审计
│   ├── admin.py            # Django Admin CRUD（Unfold 主题）
│   ├── unfold_dashboard.py # Admin 首页统计卡片
│   ├── views.py            # 仪表盘、服务器详情、告警、状态
│   ├── api.py              # Django Ninja 只读 API
│   ├── mcp_server.py       # 只读 stdio MCP（Django ORM）
│   ├── services/
│   │   ├── scanning.py     # 本地/SSH 扫描编排、auto_plan 触发
│   │   ├── plans.py        # 规则读取、Dry-run 计划生成（本地/远程）
│   │   ├── thresholds.py   # 每服务器阈值
│   │   ├── alerts.py       # 由快照生成告警（在 scanning 内）
│   │   ├── notifications.py# 邮件/Webhook
│   │   └── ai.py           # Anthropic/OpenAI 兼容分析
│   ├── management/commands/
│   │   ├── run_due_scans.py# 到期扫描（launchd/cron）
│   │   └── mcp_server.py   # 只读后台 MCP
│   ├── templates/core/     # 仪表盘/详情/告警/状态
│   └── static/core/        # 轻量 CSS
└── pytest.ini
```

## 3. 数据模型

| 模型 | 用途 |
| --- | --- |
| `Server` | 名称、本机/远程、host、SSH 端口/用户/私钥路径、远程项目/DB 路径、启用、标签 |
| `ScanSchedule` | 间隔、扫描根、深度、时间/条目预算、摘要深度/阈值、下次运行 |
| `ThresholdSetting` | 磁盘预警/严重、目录增长、新增大目录、日志增长 |
| `HandlingPolicy` | 仅提醒 / AI 辅助 / 自动生成 Dry-run 计划（不删除） |
| `AISettings` | 提供商、模型、Base URL、最大 token、API Key **环境变量名** |
| `NotificationSettings` | 邮件、Webhook 环境变量名、最低级别 |
| `ScanSnapshot` | 每次扫描的 JSON 报告（磁盘、目录、大文件、异常、限制） |
| `ScanJob` | 手动/定时任务状态、耗时、错误 |
| `CleanupPlan` | Dry-run 清理计划：规则版本、候选文件、分类合计、风险、人工校验项、人工审核状态/备注、AI 清理建议 |
| `Alert` | 异常告警、确认状态 |
| `AuditEvent` | 扫描/配置操作审计（不含密钥） |

## 4. 扫描执行

### 本机

`Server.is_local=True` 时，后台直接调用 `disksentry` 库：

- `scan_tree()` 只读扫描；
- 每个服务器独立 SQLite：`backend/data/servers/server-<id>.db`；
- `detect()` 与上一个同根快照比较；
- `render_json()` 生成统一 JSON，写入 `ScanSnapshot.payload`。

### 远程

`Server.is_local=False` 时，后台通过 SSH 执行：

```bash
cd <remote_project_path> && PYTHONPATH=src python3 -m disksentry \
  --quiet --db <remote_db_path> scan --root <root> ... --json
```

要求：

- 目标服务器已放置本项目（复制即可，无第三方依赖；Python 3.11+）。
- 后台主机能 SSH 到目标；使用 `ssh_key_path` 或 SSH agent。
- `host/user/port/path` 均经过正则与绝对路径校验；命令用 `shlex.quote`，不使用 `shell=True`。
- 远程扫描写入目标服务器上的 `remote_db_path`（用于历史比较），后台只保存返回的 JSON。

## 5. 调度

没有常驻调度器。使用系统调度调用管理命令：

```bash
# 先看哪些到期
.venv/bin/python backend/manage.py run_due_scans --dry-run

# 执行到期计划（带文件锁，避免重叠）
.venv/bin/python backend/manage.py run_due_scans
```

### 5.1 macOS 守护进程（推荐本机使用）

后台与调度器都已提供 launchd 守护：

| Label | 作用 | 安装脚本 |
| --- | --- | --- |
| `com.disksentry.admin` | Django 后台，127.0.0.1:8770，KeepAlive + RunAtLoad | `scripts/install-admin.sh` |
| `com.disksentry.scheduler` | 每 5 分钟执行 `run_due_scans` | `scripts/install-scheduler.sh` |

`com.disksentry.admin` 使用 `launchd` 的 `KeepAlive`，进程崩溃或退出后会自动拉起；开机/登录时由 `RunAtLoad` 启动。日志在 `backend/data/logs/admin.out.log` / `admin.err.log`。

查看状态：

```bash
launchctl print gui/$(id -u)/com.disksentry.admin
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/
```

停止/卸载：

```bash
launchctl bootout gui/$(id -u)/com.disksentry.admin
rm ~/Library/LaunchAgents/com.disksentry.admin.plist
```

AI Key 由 `scripts/run-admin.sh` 在启动时从本机凭据文件读取，不写入仓库或 plist；读取失败时 AI 功能自动跳过，不影响后台启动。

已提供：

- macOS：`deploy/com.disksentry.scheduler.plist` + `scripts/install-scheduler.sh`（每 5 分钟，安装到 `~/Library/LaunchAgents`）。本机已安装 `com.disksentry.scheduler`，验证 runs=2 / exit 0。
- Linux：`deploy/disksentry-scheduler.service.example` + `.timer.example`（每 5 分钟）。
- 手动 cron：

```cron
*/5 * * * * cd /Users/xulong/Work/Website/DiskSentry && .venv/bin/python backend/manage.py run_due_scans >> backend/data/logs/scheduler.out.log 2>&1
```

同一任务只配置一个调度入口。`run_due_scans` 使用文件锁，重叠执行会跳过。

## 6. 处理策略与执行器边界

- `manual`：只创建告警，人工处理。
- `ai_assist`：扫描后对达到最低级别的快照调用 AI 分析（需启用并配置 Key），结果只写入快照，供人工参考。
- `auto_plan`：扫描完成后，按规则配置中已启用的规则自动生成 Dry-run 计划（远程为各服务器 `/opt/disksentry/config/rules.toml`），写入 `CleanupPlan`；没有启用规则时记录“无候选”。
- 手动计划：服务器详情页“生成 Dry-run 计划”使用已启用规则；“清理规则”页可对任意规则（包括默认禁用的示例规则）生成计划。
- 计划页展示候选文件、规则版本、分类合计、风险和人工校验项，并根据关联快照展示磁盘负荷；**不包含执行函数**。
- 候选文件逐项给出类型/用途说明和清理建议（`backend/core/services/plan_advice.py`），不依赖 AI 也能看懂。
- 人工审核：状态 `pending_approval` 的计划可“确认计划”或“驳回”并填写备注；只更新审核状态、审核人、时间并写审计事件，**不删除文件**。确认后状态为 `confirmed`（“已人工确认（未执行删除）”）。
- AI 清理建议：计划页“AI 生成清理建议”按需调用已配置 AI，输入路径脱敏后的计划摘要，结果存入 `CleanupPlan.ai_analysis` 供参考；不执行任何操作。
- `auto_execute`：**不存在**。执行器需先提交威胁模型、设计、测试计划、隔离/恢复方案，并经用户明确批准。

## 7. AI 设置

- 支持 `anthropic` 与 `openai_compatible`。
- API Key 不写入数据库：`AISettings.api_key_env` 指定环境变量名（默认 `ANTHROPIC_API_KEY`）。
- 页面只显示“是否已配置”，不显示值。
- 发给 AI 的是脱敏摘要（路径经 `redact_path`），不含文件内容；Prompt 明确告知文件名/路径是不可信数据。
- 通知/扫描不会因 AI 失败而中断；错误只记录类型，不记录 Key。

## 8. API

认证：`X-API-Key`，值来自 `DISKSENTRY_API_TOKEN`；未配置时 API 拒绝请求。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/servers` | 服务器列表 |
| GET | `/api/servers/{id}` | 服务器详情 |
| GET | `/api/servers/{id}/latest` | 最新快照（含 payload） |
| GET | `/api/servers/{id}/snapshots?limit=20` | 快照历史 |
| GET | `/api/alerts?active_only=true&limit=50` | 告警 |
| GET | `/api/status` | AI/通知/API 配置状态（不含密钥） |

OpenAPI 文档：`/api/docs`。

## 9. 只读 MCP

```bash
.venv/bin/python backend/manage.py mcp_server
```

工具：`list_servers`、`server_summary`、`server_anomalies`、`scan_history`、`latest_report`。全部只读，无 Shell/写入/删除。Claude Desktop 可用 stdio 启动该命令（本地）或通过 SSH 启动。

Claude Desktop 配置示例（`~/Library/Application Support/Claude/claude_desktop_config.json`）：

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

修改配置后需重启 Claude Desktop。注意：该配置会让 Claude Desktop 启动一个带 Django ORM 权限的本地进程；只读工具本身没有写接口。

已验证：用真实 stdio 子进程完成 `initialize`、`tools/list`、`tools/call`（`list_servers`、`server_summary`），协议版本 `2025-06-18`，退出码 0。已在 Claude Desktop 中加载 `disksentry-admin`，并实测 `list_servers` 返回两台服务器。

## 10. 安全

- 登录：Django auth；仪表盘 `login_required`；Admin 仅 staff/superuser。
- CSRF：所有 POST 表单带 `{% csrf_token %}`；API 使用 API Key，不依赖 Cookie。
- 密钥：AI/Webhook 只从环境变量；SSH 只保存私钥路径，不保存私钥内容或密码。
- 命令注入：SSH 命令用参数列表 + `shlex.quote`；host/user/port/path 校验；不使用 `shell=True`。
- 路径：远程项目/DB/config 必须是绝对路径，拒绝 `..` 与换行。
- 输出：模板自动转义；AI 文本用 `linebreaks` 渲染，不 `safe`。
- 日志：`backend/data/admin.log` 5MB×3；不记录密钥；错误只记录类型/摘要。
- 数据：SQLite 文件位于 `backend/data/`，已 gitignore；生产建议 PostgreSQL（需单独评估迁移）。

## 11. 验证

```bash
.venv/bin/python backend/manage.py check
.venv/bin/python backend/manage.py makemigrations --check --dry-run
(cd backend && ../.venv/bin/python -m pytest)
python3 -m pytest tests
ruff check src tests backend
```

当前测试：后端 21 项、CLI 78 项通过（1 项 macOS `/proc` 跳过）。

## 12. 已知限制 / 下一阶段

- 远程扫描要求目标已有本项目；尚未实现“从后台一键部署 agent”。
- `auto_plan` 已接入后台，但只在扫描后使用**已启用**规则；默认配置没有启用规则。
- 没有执行器；真实删除、自动清理、回收站操作均需人工/宝塔面板。
- SQLite 适合单用户低并发；生产部署已提供 PostgreSQL + Gunicorn/Nginx 配置，见 `docs/PRODUCTION.md`。
- 后台 MCP 已通过真实 stdio 客户端测试，并已在 Claude Desktop 中加载验证。
- macOS launchd 已安装并验证；Linux 使用 systemd timer 示例。
