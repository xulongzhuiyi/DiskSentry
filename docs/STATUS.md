# 当前状态

> 更新时间：2026-12-29

## 已完成

### 只读 agent 与服务器审计

- **Stage 0 只读审计**：通过 `root@139.196.139.148:12272` 采集 OS、磁盘、目录、日志、备份、HIDS、服务与调度；未写入、未安装、未重启、未改配置、未建任务。报告见 `docs/STAGE0-AUDIT.md`。
- **服务器维护（经批准）**：
  - 日志轮转：修复 `/var/log` 因缺 `su root syslog` 被整体跳过的问题，新增 messages/applogs 配置。见 `docs/LOGROTATE.md`。
  - journald：`--vacuum-size=200M`，1.1G → 149.6M。见 `docs/JOURNALD.md`。
  - HIDS：官方 `set_log` 设置 100MB/5 天/3 份，675M → 500M。见 `docs/HIDS.md`。
  - atop：`LOGGENERATIONS` 28 → 14，删除 226M 旧文件，422M → 207M。见 `docs/ATOP.md`。
  - 回收站：只读审查 16 项/3.7G，未删除。见 `docs/RECYCLE-BIN-REVIEW.md`。
- **只读核心**：路径保护、挂载识别、扫描器、SQLite 快照、异常检测、规则引擎、候选、Dry-run 预览、JSON/Markdown 报告、CLI 只读 MCP。
- **测试服务器 agent**：已部署到 `/opt/disksentry`（`src`、`pyproject.toml`、`config/rules.toml`），远程 CLI 版本 `0.1.0`；后台服务器记录已启用。

### 中央后台

- Django 5.2 + Admin + django-unfold + Django Ninja + Templates；服务器、扫描计划、阈值、处理策略、AI/通知设置、快照、任务、告警、审计、清理计划。
- 本地/SSH 远程扫描；远程命令参数校验 + `shlex.quote`，无 `shell=True`。
- **远程扫描验证**：测试服务器 job #4 成功，快照 #4，根 `/`，0 异常，未截断。
- **AI 真实调用验证**：使用可用 OpenAI 兼容接口（MiMo）对快照 #4 生成 1,284 字分析；Key 仅通过临时环境变量传入，未写入数据库/日志。
- **auto_plan 已接入**：处理策略为 `auto_plan` 时，扫描后按已启用规则自动生成 `CleanupPlan`；服务器详情/清理计划/规则页面可查看候选和 Dry-run 预览。远程计划联调成功：`rotated-logs` 规则生成 16 个候选（42.3 KiB）。
- **后台 MCP 真实 stdio 测试**：`initialize`、`tools/list`、`tools/call`（`list_servers`、`server_summary`）通过，协议 `2025-06-18`，退出码 0。已在 Claude Desktop 中加载 `disksentry-admin`，并实测 `list_servers` 返回两台服务器。
- **Admin UI**：Unfold 主题、自定义统计卡片、中文标签、下拉过滤器、状态徽章、分页/全宽列表。
- **调度与守护**：`run_due_scans` 带文件锁；macOS launchd 已安装后台守护 `com.disksentry.admin`（KeepAlive + RunAtLoad，崩溃后实测自动拉起）和调度器 `com.disksentry.scheduler`（每 5 分钟，已验证 runs=2 / exit 0），并提供 Linux systemd timer 示例。
- **生产化配置**：SQLite/PostgreSQL 切换、Gunicorn 配置、Nginx/HTTPS 示例、systemd 服务、SQLite 备份脚本与生产清单，见 `docs/PRODUCTION.md`。
- **测试**：后端 26 项通过；CLI 78 项通过（1 项 macOS `/proc` 跳过）；`ruff check` 通过；浏览器实测服务器详情、计划详情、规则页。
- **服务器纳管（2026-12-29）**：后台已登记并启用全部 8 台真实服务器：
  - 徐龙-上海 `139.196.139.148`（已部署 agent，最近扫描成功）
  - 徐龙-广东（个人） `114.132.240.136`
  - 君华-德国 `47.245.129.106`
  - 君华-美国 `47.88.87.78`
  - 君华-上海 `139.224.69.97`
  - 君华-杭州 `121.40.25.252`
  - 良友-杭州 `120.26.72.235`
  - 良友-美国 `47.88.21.99`
  - 所有服务器已配置 SSH 端口 12272、root、独立密钥路径（徐龙-上海使用 `~/.ssh/id_ed25519`，其余使用 `/Users/xulong/Work/Python/Website/Server/key/<ip>_id_ed25519`）、远程路径 `/opt/disksentry` 和扫描计划（每小时，根 `/`）。
  - 6 台 CentOS 系服务器的 `remote_python` 设为 `/www/server/panel/pyenv/bin/python3`（3.13.14）；徐龙-上海与徐龙-广东使用 `python3`（3.12.3）。
  - 本机演示服务器已停用，不计入 8 台。
  - **部署与首轮扫描验证（2026-12-29）**：`./scripts/deploy-agents.sh` 已把 agent 部署到全部 8 台并通过 `rules validate`；随后执行 `run_due_scans`，8 台全部 `success`（job #1028–#1035）。
  - **空清理计划提示（2026-12-29）**：修复“默认规则禁用/规则根目录不存在导致空计划但提示不明确”的问题；广东服务器用 `rotated-logs` 生成计划 `plan-c50bf40cd61a`，命中 20 个旧 `.gz` 文件（31,559 字节）。
- **计划页增强（2026-12-29）**：计划详情新增状态为 `待人工确认` 时的“确认计划 / 驳回”人工审核（仅记录审核与审计事件，不删除）、逐文件类型说明与清理建议、关联快照磁盘负荷提示，以及按需“AI 生成清理建议”按钮；数据库迁移 `0004` 已应用。
- **分服务器清理规则（2026-12-29）**：为 8 台服务器生成并下发 `config/servers/<host>.toml`（站点日志、免费 WAF 日志、站点历史日志备份、APT/自动更新日志、Let's Encrypt、OneAV 残留或轮转日志、SSSD 轮转日志，按服务器实际目录启用）；`scripts/deploy-agents.sh` 支持按服务器打包配置，新增 `scripts/deploy-rules.sh` 只下发规则。
  - 远程验证：8 台全部 `rules validate` 通过（4/3/2/2/2/2/2/2 条规则）。
  - 验证 Dry-run 计划 #8–#15 全部非空：上海 66 个（7.49MB）、广东 500 个（9.92MB，命中上限）、德国 507 个（59.4MB，含 OneAV 卸载残留）、君华美国 503 个（21.9MB）、君华上海 402 个（27.5MB）、君华杭州 503 个（46.6MB）、良友杭州 506 个（45.6MB）、良友美国 504 个（7.26MB）。
  - 计划页已区分“宝塔免费 WAF 日志”“站点历史日志备份（压缩）”等细分类型，均只生成候选，不删除。

## 当前运行

- 本地后台：`http://127.0.0.1:8770`，由 launchd `com.disksentry.admin` 托管（KeepAlive，崩溃自动重启）。管理员 `admin`，密码在 `backend/.admin-password`（已 gitignore，请登录后修改）。
- 测试服务器：`root@139.196.139.148:12272`，agent 在 `/opt/disksentry`，规则配置已部署。
- GitHub 私有仓库：<https://github.com/xulongzhuiyi/DiskSentry>。

## 下一步

1. **查看首轮扫描结果**：8 台服务器已全部扫描成功；君华-上海/德国/杭州、徐龙-广东各 1 条未确认告警，徐龙-上海 11 条，可在后台查看详情。
2. **定时任务已安装**：`com.disksentry.admin`（后台守护）与 `com.disksentry.scheduler`（每 5 分钟）均由 launchd 托管；日志在 `backend/data/logs/`。
2. **Claude Desktop 已接入**：`disksentry-admin` 已在 Claude Desktop 中加载，`list_servers` 实测返回两台服务器；后续可直接让 Claude 查询快照、异常和扫描历史。
3. **启用清理规则**：默认 `config/rules.toml` 没有启用规则；确认哪些示例规则可用于自动计划后，把 `enabled` 改为 `true`（仍只生成 Dry-run）。
4. **生产部署**：按 `docs/PRODUCTION.md` 选择 PostgreSQL + Gunicorn + Nginx/HTTPS，并配置备份。
5. **Stage 6 执行器**：仍不存在；需单独威胁模型、设计、测试与明确批准。

## 审计关键事实

- 磁盘 40G，约 20G 已用、18G 可用（约 53%）；inode 12%。
- 主要占用：`/www` 11G（swap 4G、server 3.4G、backup 2.9G）、`/.Recycle_bin` 3.7G、`/usr` 3.5G、`/var` 2.8G。
- 已处理：journald 149.6M、HIDS 500M、atop 207M；`/var/log/messages` 与面板 `task.log` 已轮转。
- 可回收但需人工确认：回收站 3.7G、唯一全量备份 2.5G（2026-10-17）、旧面板 pyenv 513M、旧 MySQL 数据 215M、旧 PHP/Nginx 备份 110M。
- 当前无 MySQL/Redis/PHP/Docker；站点以 Python/静态为主。
- 安全：`restore.log` 含明文 MySQL 口令，已在报告中脱敏；建议轮换/脱敏。`bt-agent-mcp` 8765、`frps` 暴露面仍需复核。

## 阻塞项 / 待决定

- 无阻塞项；Claude Desktop 已接入并验证。
- 回收站、旧 pyenv、旧 MySQL 数据、旧备份是否可删，需要用户确认。
- 生产上线需要实际域名、证书、数据库与备份位置。
- `history_check` 来源、`bt-agent-mcp`/`frps` 暴露面需要安全复核。

## 继续前注意事项

- 当前代码**没有任何删除能力**；不要添加“顺便执行”的逻辑。
- `/www/cache/wpcache`、`/www/wwwroot`、`/www/server`、MySQL、Binlog、HIDS、备份、证书、SSH/配置、swap、回收站、journald、atop、APT 缓存、`/var/backups` 的保护在 `src/disksentry/paths.py` 中硬编码，配置不能覆盖。
- 服务器上的任何写操作（包括清空回收站、备份删除）都必须单独批准。
- 清理计划全部是 Dry-run；执行器不存在。
- `anomaly`、`candidates`、`preview` 需要显式 `--config` 才会使用非默认阈值/规则。
