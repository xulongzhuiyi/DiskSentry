# 技术架构

> 更新时间：2026-12-01

## 系统概览

```text
Linux 服务器
  ├─ disksentry CLI（只读）
  │   ├─ PathGuard       保护路径 / 路径规范化 / 挂载边界
  │   ├─ Scanner         os.scandir + lstat，受控深度/时间/数量
  │   ├─ SQLite          快照、目录摘要、异常、规则版本、计划、审计
  │   ├─ Anomaly         历史比较，本地规则，不调用 AI
  │   ├─ RuleEngine      TOML 规则，保护路径校验
  │   ├─ Candidates      只读枚举 + 逐文件保护校验
  │   ├─ Preview         Plan ID / 摘要 / 风险 / 校验条件（不执行）
  │   └─ Reports         JSON / Markdown / 脱敏 AI 摘要
  └─ disksentry mcp（stdio，只读工具，无 Shell/写入/删除）

macOS
  └─ Claude Desktop ──stdio──► disksentry mcp ──► SQLite / 只读扫描
```

## 模块与职责

| 模块 | 职责 |
| --- | --- |
| `paths.py` | 路径规范化、真实路径、保护策略、批量根校验、敏感文件名、MCP 白名单 |
| `mounts.py` | `/proc/self/mountinfo` 解析、虚拟文件系统识别、挂载点/设备判断 |
| `scanner.py` | 磁盘摘要、目录树扫描、大文件、目录深入、类型/时间分桶、错误与限制 |
| `models.py` | 数据类：扫描结果、目录摘要、异常、规则、候选、计划 |
| `storage.py` | SQLite schema、迁移、快照/异常/规则版本/计划/审计读写 |
| `anomaly.py` | 磁盘阈值、目录增长、新增大目录、日志增长 |
| `rules.py` | TOML 加载、规则校验、规则版本哈希 |
| `candidates.py` | 规则匹配、年龄/大小/保留/上限、保护路径二次校验 |
| `preview.py` | 计划生成、风险聚合、预计空间、执行前校验条件 |
| `reports.py` | Markdown/JSON、AI 摘要、脱敏 |
| `sanitize.py` | 路径脱敏（用户名、敏感后缀） |
| `mcp_server.py` | stdio JSON-RPC、工具 schema、路径白名单、预算、分页 |
| `cli.py` | argparse 子命令、输出、退出码 |

## 数据流

```text
scan ──► ScanResult ──► SQLite scan_runs / disk_summary / dir_summary /
                         file_category / mtime_bucket / large_files / scan_errors
                         │
                         ├─► anomaly.detect(当前, 基线) ──► anomalies 表
                         ├─► reports.render() ──► Markdown/JSON/AI 摘要
                         └─► directory_top / growth_report / anomaly_report

rules.toml ──► RuleSet.validate ──► candidates.collect ──► Preview ──► cleanup_plans
                                                              │
                                                              └─► cleanup_plan_items
```

## 数据模型（SQLite）

- `scan_runs`：一次扫描的元数据（根、参数、时间、状态、限制、截断）。
- `disk_summary`：挂载点容量。
- `dir_summary`：路径、深度、总字节、文件数、子目录数、最早/最新 mtime、保护标记、部分标记。
- `file_category` / `mtime_bucket`：分类与时间分布。
- `large_files`：Top N 大文件。
- `scan_errors`：权限/消失/跳过原因。
- `anomalies`：类型、路径、指标、值、基线、变化、严重级别、详情。
- `rule_versions`：规则文件 SHA256、版本、创建时间、内容摘要。
- `cleanup_plans` / `cleanup_plan_items`：计划头与精确候选条目；**不执行**。
- `audit_log`：操作、时间、主体、详情。

## 接口

### CLI

`disk`、`scan`、`top`、`inspect`、`large`、`snapshot list|compare`、`anomaly`、`rules list|validate`、`candidates`、`preview`、`report`、`mcp`。

### MCP（只读）

`disk_summary`、`directory_inspect`、`directory_top`、`find_large_files`、`growth_report`、`anomaly_report`、`cleanup_candidates`、`cleanup_preview`、`cleanup_history`、`generate_ai_report`。

## 部署与运行

- 仅需 Python 3.11+；`PYTHONPATH=src python3 -m disksentry ...` 或 `pip install -e .`。
- SQLite 默认 `~/.local/share/disksentry/disksentry.db`；可用 `--db`/`DISKSENTRY_DB`。
- MCP 由 Claude Desktop 以 stdio 子进程启动；不监听端口。
- 定时任务暂不配置；经批准后优先宝塔计划任务，不重复配置 systemd timer。

## 安全边界

- 扫描：只 `stat`/`scandir`，不读取文件内容；不跟随符号链接；不跨文件系统；跳过虚拟文件系统。
- 规则：根路径不得进入保护路径或 `/www/wwwroot`；默认禁用。
- 候选：逐文件 `PathGuard.check_cleanup`；符号链接/特殊文件拒绝。
- 计划：只写本地 DB 与可选 JSON；无执行函数。
- MCP：工具白名单、路径白名单、调用/时间/结果预算；无 Shell/写入/删除。
- Stage 0 审计后新增保护：`/www/swap`、回收站、`/www/server` 整树、`/var/log/journal`、`/var/log/atop`、`/var/cache/apt`、`/var/backups`。

## 已知限制

- 默认 `--depth` 限制导致目录大小为“已访问部分”，不是递归总大小；报告明确标注。
- 目录摘要默认只保存到 `--summary-depth` 或超过阈值的目录；未保存目录无法做历史增长比较。
- 硬链接按 inode 去重计算大小，但文件计数按目录项计数。
- macOS 无 `/proc/self/mountinfo` 时使用 `mount` 输出/单挂载回退，生产以 Linux 为准。
- 备份有效性、HIDS 产品识别、执行器隔离均未实现，属后续阶段。

## Django 管理后台（v0.2 MVP）

```text
浏览器 / Claude Desktop
  ├─ Django Templates（仪表盘、服务器详情、告警、状态）
  ├─ Django Admin（服务器/计划/阈值/策略/AI/通知 CRUD）
  ├─ Django Ninja /api（X-API-Key 只读）
  └─ manage.py mcp_server（stdio 只读 MCP）
        │
        ▼
  core.services.scanning
  ├─ 本机：disksentry.scanner + Storage + anomaly.detect
  └─ 远程：SSH + 远端 disksentry CLI --json
        │
        ▼
  ScanSnapshot.payload / Alert / ScanJob / AuditEvent
```

- 配置与数据：Django ORM（SQLite MVP）；每台本机服务器的扫描历史在 `backend/data/servers/server-<id>.db`。
- 调度：`run_due_scans` 管理命令 + launchd/cron/宝塔任务；文件锁防重叠；无 Redis/Celery。
- 处理模式：manual / ai_assist / auto_plan；`auto_execute` 不存在。
- AI：Anthropic 或 OpenAI 兼容；Key 只读环境变量；发送脱敏摘要。
- 安全：Django auth、CSRF、API Key、SSH 参数校验与 `shlex.quote`、无 `shell=True`、无删除执行器。
