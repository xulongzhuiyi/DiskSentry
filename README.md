# DiskSentry

> [!WARNING]
> **版本 0.1 — 早期实验原型，非成熟产品**
> 本项目已停止继续开发，仅作学习、实验和代码留存。功能完整性、清理建议准确性、安全性和稳定性均未达到生产可用标准，请勿用于生产环境。生产环境请使用宝塔面板自带的磁盘告警与 AI 清理能力，并做好备份。

## 项目是什么

- 用途：为 Ubuntu/Linux + 宝塔服务器提供轻量、只读优先的磁盘空间监控、占用分析、快照趋势、异常增长发现和安全清理**预览**。
- 解决什么问题：系统盘接近写满时，快速定位占用、发现异常增长、生成可审计的清理候选与 Dry-run 计划；把常规统计交给程序，把未知/异常分析交给受限只读 MCP。
- 当前边界：**没有删除能力**。所有清理相关命令只生成计划，不触碰文件。

## 功能

1. 磁盘/挂载点容量与剩余空间概览。
2. 受控深度的目录占用排行与按需深入。
3. 大文件发现。
4. 文件类型、修改时间分布、数量统计。
5. SQLite 扫描快照、历史比较与增长报告。
6. 磁盘阈值与目录增长异常检测（本地，不调用 AI）。
7. 清理规则（路径、年龄、大小、类型、数量/保留、排除、启停、风险）与候选预览。
8. 唯一 Plan ID、规则版本、风险、预计释放空间、校验条件。
9. JSON / Markdown 报告与脱敏 AI 摘要。
10. 受限只读 MCP（10 个工具，无 Shell、无写入、无删除）。
11. 保护路径多层强制：扫描标记 → 规则校验 → 候选生成 → 计划生成。

## 环境要求

- Linux（生产目标）或 macOS（开发/测试）。
- Python 3.11+。运行时**零第三方依赖**；开发测试需要 `pytest`（可选 `ruff`）。
- SQLite 由 Python 标准库提供。

## 安装

```bash
# 在项目根目录
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e ".[dev]"
```

不安装也可以直接运行：

```bash
PYTHONPATH=src python3 -m disksentry --help
```

## 配置

| 变量 | 说明 | 必填 |
| --- | --- | --- |
| `DISKSENTRY_DB` | SQLite 路径，默认 `$XDG_DATA_HOME/disksentry/disksentry.db` | 否 |
| `DISKSENTRY_CONFIG` | 规则配置，默认 `config/rules.toml` | 否 |
| `DISKSENTRY_MCP_ALLOWED_ROOTS` | MCP 只读允许根目录，冒号分隔 | 否 |
| `DISKSENTRY_MCP_MAX_CALLS` | 单会话最大工具调用次数，默认 60 | 否 |
| `DISKSENTRY_MCP_CALL_SECONDS` | 单次工具调用时间预算，默认 10 | 否 |

> 只写变量名与说明，真实值放 `.env`（不进 Git）。

## 使用方法

```bash
# 磁盘概览
disksentry disk

# 只读扫描（默认深度 2、120 秒预算，保存到 SQLite）
disksentry scan --root / --depth 2 --time-budget 120

# 最新快照的目录 Top
disksentry top --limit 20

# 现场深入查看（只读）
disksentry inspect /var/log --depth 2

# 大文件
disksentry large --root / --min-size 100M --limit 50

# 快照列表 / 比较
disksentry snapshot list
disksentry snapshot compare 1 2

# 异常报告
disksentry anomaly

# 规则校验与候选（Dry-run）
disksentry rules validate
disksentry candidates --rule example-app-logs
disksentry preview --rule example-app-logs --out plan.json

# 报告
disksentry report --run latest --format markdown --out report.md

# 只读 MCP（stdio）
disksentry mcp
```

所有命令只读取元数据；`preview` 只写本地 SQLite 计划记录和可选 JSON 文件，不触碰被扫描文件。

## 项目结构

```text
DiskSentry/
├── src/disksentry/       # 扫描器、保护、存储、规则、预览、报告、MCP、CLI
├── backend/              # Django 管理后台、Ninja API、后台 MCP、调度命令
├── tests/                # CLI pytest，全部使用临时模拟目录
├── config/rules.toml     # 规则与异常阈值
├── config/logrotate/     # 测试服务器日志轮转配置副本
├── scripts/              # 只读审计脚本
├── examples/             # Claude Desktop MCP 配置示例（占位符，无凭据）
├── docs/                 # 项目记忆、后台、MCP 接入、部署与阶段文档
├── README.md
├── AGENTS.md
├── CLAUDE.md
└── SECURITY.md
```

## MCP 与部署

- MCP 接入（Claude Desktop / SSH stdio）：`docs/MCP-CLIENT.md`
- 服务器只读部署步骤：`docs/DEPLOY.md`
- 配置示例：`examples/claude_desktop_config.example.json`

## 管理后台（Django MVP）

技术栈：Django 5.2 LTS + Django Admin + django-unfold + Django Ninja + Django Templates；SQLite；不引入 Redis/Celery/Docker。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[web,dev]"
.venv/bin/python backend/manage.py migrate
.venv/bin/python backend/manage.py createsuperuser
.venv/bin/python backend/manage.py runserver 127.0.0.1:8770
```

- 仪表盘：<http://127.0.0.1:8770/>
- Django Admin（服务器、阈值、策略、AI/通知设置）：<http://127.0.0.1:8770/admin/>
- API 文档：<http://127.0.0.1:8770/api/docs>（需 `X-API-Key: $DISKSENTRY_API_TOKEN`）
- 后台 MCP（只读）：`.venv/bin/python backend/manage.py mcp_server`

调度采用系统 launchd/cron 调用管理命令，不常驻进程：

```bash
.venv/bin/python backend/manage.py run_due_scans --dry-run
.venv/bin/python backend/manage.py run_due_scans
```

边界：当前没有执行器；`auto_plan` 也只做提醒/分析，不删除文件。AI Key 只从环境变量读取，不写入数据库或页面。远程扫描需要目标服务器已放置 DiskSentry 项目；详见 `docs/BACKEND.md`。

## 项目记忆

- AI 入口：`AGENTS.md`
- 当前状态：`docs/STATUS.md`
- 开发历史：`docs/DEVLOG.md`
- 架构：`docs/ARCHITECTURE.md`
- 需求：`docs/REQUIREMENTS.md`
- 决策：`docs/DECISIONS.md`
- 避坑：`docs/PITFALLS.md`
- Stage 0 审计：`docs/STAGE0-AUDIT.md`
- 日志轮转修复：`docs/LOGROTATE.md`
- Journald 清理：`docs/JOURNALD.md`
- HIDS 保留策略：`docs/HIDS.md`
- Atop 日志处理：`docs/ATOP.md`
- 回收站审查：`docs/RECYCLE-BIN-REVIEW.md`
- 管理后台：`docs/BACKEND.md`

## 常见问题

- **扫描结果比 `du` 小**：`--depth` 限制只统计已访问层级，报告会标注“部分统计”。需要更完整数据时增大 `--depth` 与 `--max-entries`、`--time-budget`。
- **扫描跳过了某些目录**：默认不跨文件系统、不进入 `/proc`、`/sys`、`/dev` 等虚拟文件系统、不跟随符号链接。
- **规则根路径被拒绝**：规则根不能是 `/www/wwwroot`、`/www/cache/wpcache` 或其祖先/后代，也不能是保护路径。
- **MCP 拒绝路径**：MCP 只允许白名单根目录；可通过 `DISKSENTRY_MCP_ALLOWED_ROOTS` 调整，但保护路径仍只读。
- **数据库在哪**：默认 `~/.local/share/disksentry/disksentry.db`，可用 `--db` 或 `DISKSENTRY_DB` 指定。

## 版本信息

- 当前版本：**v0.1（实验原型，非成熟产品）**
- 开源许可：MIT（完全开放）
- GitHub：<https://github.com/xulongzhuiyi/DiskSentry>
