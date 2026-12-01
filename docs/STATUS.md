# 当前状态

> 更新时间：2026-12-01

## 已完成

- 阅读项目资料（项目说明、开发指令、工具评估与架构、决策记录、任务清单）与 Developer-Resources 规范。
- **Stage 0 只读审计已完成**：通过 `root@139.196.139.148:12272`（现有 ed25519 密钥）采集 OS、磁盘、目录、日志、备份、HIDS、服务与调度；未写入、未安装、未重启、未改配置、未建任务。报告见 `docs/STAGE0-AUDIT.md`。
- 建立项目骨架、安全策略、需求、架构、决策、避坑与开发日志文档。
- 实现只读核心：路径保护、挂载识别、扫描器、SQLite 快照、异常检测、规则引擎、候选、Dry-run 预览、JSON/Markdown 报告、只读 MCP、CLI。
- 根据审计结果新增代码保护：swap、回收站、`/www/server` 全树、journald、atop、APT 缓存、`/var/backups`。
- **日志轮转已修复（2026-12-01，经批准）**：发现 `/var/log` 为 `root:syslog 0775` 且原 rsyslog 配置缺 `su`，实际导致 `/var/log` 全部日志被跳过；已补 `su root syslog`，新增 messages/applogs 配置，并强制轮转验证。详见 `docs/LOGROTATE.md`。
- **journald 已清理（2026-12-01，经批准）**：`journalctl --vacuum-size=200M` 释放 1016.4M，journal 1.1G → 149.6M；保留 boot `-1`/`0`；journald 未重启。详见 `docs/JOURNALD.md`。
- **HIDS 保留策略已调整（2026-12-01，经批准）**：通过官方 `set_log` 设置 `log_size=100MB`、`log_retention=5` 天、`log_max_per_day=3`；HIDS 675M → 500M；`high_log.json` 约 400M，插件 500MB 自截断；PID 未变。详见 `docs/HIDS.md`。
- **atop 日志已处理（2026-12-01，经批准）**：`LOGGENERATIONS` 28 → 14，执行 `atop.service` 同一官方 `find` 命令删除 226M 的 `atop_20261101`；422M → 207M；atop 未重启。详见 `docs/ATOP.md`。
- **回收站已只读审查（2026-12-01）**：`/.Recycle_bin` 16 项、3.7G、43,782 文件；chinapeek/junhuapeek 不在 10-17 全量备份恢复日志，MySQL 建库失败；不建议整体清空，未删除任何内容。详见 `docs/RECYCLE-BIN-REVIEW.md`。
- **Django 管理后台 v0.2 MVP（2026-12-01）**：Django 5.2 + Admin + Django Ninja + Templates；服务器、扫描计划、阈值、处理策略、AI/通知设置、扫描快照、告警、只读 API、只读后台 MCP、`run_due_scans` 调度命令。后端 18 项测试通过。详见 `docs/BACKEND.md`。
- **Admin UI 已换 django-unfold（2026-12-02）**：Unfold 0.111 + 自定义侧边栏/统计卡片 + 字段标签中文化；服务器表单、列表、登录页均已换主题。
- **Admin 列表已美化（2026-12-02）**：Unfold 下拉过滤器、状态/级别/启用徽章、中文表头、分页与全宽列表；服务器/告警/快照/AI 设置已验证。
- 本地开发服务：`http://127.0.0.1:8770`；管理员 `admin`，密码在 `backend/.admin-password`（已 gitignore，请登录后修改）。已有一份“本机演示”快照。
- GitHub 私有仓库：<https://github.com/xulongzhuiyi/DiskSentry>，`main` 已推送（初始提交 `ac7141c`）。
- 后台已登记测试服务器 `root@139.196.139.148:12272`（禁用状态；需先把项目部署到 `/opt/disksentry`，再启用扫描）。
- 验证：`pytest` 78 passed / 1 skipped；后端 18 passed；`ruff check` 通过；模拟目录端到端 CLI 与 MCP stdio 通过；浏览器实测仪表盘/详情/Admin/API 文档。

## 审计关键事实

- 磁盘 40G，20G 已用，18G 可用（53%）；inode 12%；无立即写满风险。
- 主要占用：`/www` 11G（swap 4G、server 3.4G、backup 2.9G）、`/.Recycle_bin` 3.7G、`/usr` 3.5G、`/var` 2.8G。
- 主要增长源：HIDS `high_log.json` 约 400M（插件 500MB 自截断）；atop 已从 422M 降到 207M；journald 已从 1.1G 清理到 149.6M，`/var/log/messages` 与面板 `task.log` 已轮转。
- 可回收但需人工确认：回收站 3.7G、唯一全量备份 2.5G（2026-10-17）、旧面板 pyenv 513M、旧 MySQL 数据 215M、旧 PHP/Nginx 备份 110M。
- 当前无 MySQL/Redis/PHP/Docker；站点以 Python/静态为主。
- 关键服务：bt、btpanelhids、bt-agent-mcp（8765）、fail2ban、frps（60022/7000/894/7500）、history_check、nginx、atop、rsyslog。

## 进行中

- 当前任务：等待用户逐项决定审计后的处理动作（日志轮转、journald vacuum、HIDS 保留、回收站/备份/旧数据处理）。
- 涉及文件：`docs/STAGE0-AUDIT.md`、`src/disksentry/paths.py`、`tests/test_paths.py`。

## 下一步

1. 用户确认 `docs/STAGE0-AUDIT.md` 第 11 节剩余建议项；任何服务器写操作需单独批准。
2. 验证 `backup_restore` 全量备份（SHA256、可解压、站点/MySQL 数据覆盖），再决定回收站处理。
3. 确认旧 pyenv 513M、旧 MySQL 数据 215M、旧数据库导出是否可归档/删除。
4. 复核 `bt-agent-mcp` 8765、`frps` 暴露面与 `history_check` 来源；处理 `restore.log` 明文口令风险。
5. 审批后部署 DiskSentry 只读扫描，先 `/var/log`、`/www` 小范围试跑，再全盘。
6. 在 Claude Desktop 实测只读 MCP（stdio）并记录客户端兼容性。
7. Stage 6 执行器安全设计（需用户明确批准后才开始）。
8. 后台下一阶段：远程 agent 一键部署/升级、候选与 Dry-run 预览 UI、PostgreSQL + Gunicorn/Nginx 生产部署。
9. Git：`main` 已推送到私有仓库 `xulongzhuiyi/DiskSentry`；后续变更按需 commit/push。

## 阻塞项 / 待决定

- 服务器剩余清理/日志维护/备份验证均为写操作，需用户逐项批准。
- 回收站、旧 pyenv、旧 MySQL 数据、旧备份是否可删，需要用户确认。
- `history_check` 来源、`bt-agent-mcp`/`frps` 暴露面需要安全复核。
- 知识库 MCP 未在会话中注册，无法直接检索 WeKnora。
- Claude Desktop MCP 实测尚未进行。
- 后台生产化（HTTPS、PostgreSQL、Gunicorn/Nginx、备份）尚未实施；当前仅本地 runserver。

## 继续前注意事项

- 当前代码**没有任何删除能力**；不要添加“顺便执行”的逻辑。
- `/www/cache/wpcache`、`/www/wwwroot`、`/www/server`、MySQL、Binlog、HIDS、备份、证书、SSH/配置、swap、回收站、journald、atop、APT 缓存、`/var/backups` 的保护在 `src/disksentry/paths.py` 中硬编码，配置不能覆盖。
- 服务器上的任何写操作（包括清空回收站、备份删除）都必须单独批准；本轮只批准并执行了日志轮转、journald vacuum、HIDS 保留调整与 atop 日志处理。
- 日志轮转配置副本：`config/logrotate/`；修复记录与回滚：`docs/LOGROTATE.md`；journal 清理记录：`docs/JOURNALD.md`；HIDS 保留记录：`docs/HIDS.md`；atop 处理记录：`docs/ATOP.md`；回收站审查：`docs/RECYCLE-BIN-REVIEW.md`。
- 回收站未删除任何内容；`restore.log` 含明文数据库口令，已在报告中脱敏，建议轮换/脱敏。
- 所有候选与计划只读；真实执行需单独设计和批准。
- `anomaly`、`candidates`、`preview` 需要显式 `--config` 才会使用非默认阈值/规则。
