# 开发日志

> 按日期倒序排列，不复制 Git 提交列表。

## 2026-12-29 — 计划页人工审核、文件解释与分服务器规则

### 目标

让 Dry-run 计划页真正能帮助用户判断文件能否确认，并补齐 8 台服务器各自可用的清理规则。

### 完成内容

- 计划状态 `pending_approval` 增加“确认计划 / 驳回”表单：记录审核人、时间、备注和 `AuditEvent`，状态确认后显示“已人工确认（未执行删除）”；仍然没有任何删除或移动文件的逻辑。
- 新增 `backend/core/services/plan_advice.py`：按规则与路径解释候选文件类型（APT 压缩日志、自动更新日志、Let's Encrypt、站点访问/错误日志、OneAV 残留/轮转日志、SSSD 等），给出逐项建议与规则级汇总建议。
- 计划详情展示关联快照的磁盘使用负荷（≥80% 警告，≥90% 严重）、逐文件类型/用途列和规则级专业建议。
- AI 设置中新增计划分析：计划页“AI 生成清理建议”按需调用，只发送脱敏路径摘要和文件元数据，结果写入 `CleanupPlan.ai_analysis`，不执行任何操作。
- 新增迁移 `0004_cleanupplan_ai_analysis_cleanupplan_review_note_and_more`。
- 为 8 台服务器创建 `config/servers/<host>.toml`；`scripts/deploy-agents.sh` 改为按服务器打包对应规则；新增 `scripts/deploy-rules.sh` 仅下发规则并校验。
- 后端测试 26 项通过，`ruff check` 通过；在真实计划 `#6`（广东服务器，20 个候选文件）上验证新页面字段全部渲染。
- 用户批准后执行 `scripts/deploy-rules.sh`，8 台服务器规则全部下发并 `rules validate` 通过；为每台生成验证计划 #8–#15，全部 `pending_approval` 且非空，计划页正确区分免费 WAF 日志、站点历史日志备份、APT/自动更新、OneAV、SSSD 等类型。

### 遇到的问题

- 规则文件已在本地通过 TOML 与 `parse_config` 校验，但远程下发被自动权限模式拦截（`Remote Shell Writes`），需要在用户批准后执行 `scripts/deploy-rules.sh`。
- `/var/log` 顶层因属于保护/宽泛根，不能作为规则根；因此只针对 `/var/log/apt`、`unattended-upgrades`、`letsencrypt`、`oneav`、`sssd` 等具体子目录建规则。
- 部分服务器 `/www/wwwlogs` 的旧日志为 0 字节或均为当前活跃日志，规则保留最新 5 个且只选 30 天以上文件，避免列出仍在写入的日志。
- `/www/wwwlogs` 下除 Nginx 站点日志外还有 `free_waf_log/`（宝塔免费 WAF 日志）和 `history_backups/`（站点历史日志压缩备份）；计划页已为这两类增加独立解释，避免误当成普通访问日志。
- 多台服务器的 `/www/wwwlogs` 旧日志超过规则 `max_files=500`，验证计划只展示前 500 个；如需完整列出可后续拆分规则或提高上限并重新下发。

### 验证（证据）

- `pytest`（backend）：`26 passed`。
- `ruff check backend scripts`：通过。
- `scripts/deploy-rules.sh`：8 台全部 `OK`，规则数量分别为 4/3/2/2/2/2/2/2。
- 生成计划 #8–#15：全部 `pending_approval`、`file_count > 0`。
- 使用 Django test client 请求 `/plans/6/` 及新计划页，确认包含“人工审核”“确认计划（仅记录审核，不执行删除）”“文件类型与用途”“APT 轮转日志（压缩）”“宝塔免费 WAF 日志”“站点历史日志备份（压缩）”“OneAV 卸载残留日志”“SSSD 轮转日志”“磁盘负荷（来自关联快照）”“AI 生成清理建议”等字段。

### 遗留

- AI 计划建议按钮依赖后台环境中的 AI Key；本页尚未实际点击调用验证。
- 改动尚未提交 Git。

## 2026-12-29 — 纳管全部 8 台服务器

### 目标

把可获取到的全部真实服务器加入 DiskSentry 后台，确认是否缺少服务器，并配置连接与扫描计划。

### 完成内容

- 盘点服务器来源：`AliyunDriveToken/gui/servers.py` 与 `~/Work/Credentials/accounts.yaml` 中的 7 个 `baota-*` MCP + `bt-panel`（徐龙上海 `139.196.139.148`），共 8 台，没有缺失。
- 后台新增/更新 8 台服务器记录，全部启用：
  - 徐龙-上海 `139.196.139.148`
  - 徐龙-广东（个人） `114.132.240.136`
  - 君华-德国 `47.245.129.106`
  - 君华-美国 `47.88.87.78`
  - 君华-上海 `139.224.69.97`
  - 君华-杭州 `121.40.25.252`
  - 良友-杭州 `120.26.72.235`
  - 良友-美国 `47.88.21.99`
- 使用独立密钥路径（徐龙-上海 `~/.ssh/id_ed25519`，其余 `/Users/xulong/Work/Python/Website/Server/key/<ip>_id_ed25519`），端口统一 12272、用户 root，远程路径 `/opt/disksentry`。
- 6 台 CentOS 系服务器的 `remote_python` 设为 `/www/server/panel/pyenv/bin/python3`（3.13.14）；徐龙-上海、徐龙-广东使用 `python3`（3.12.3）。
- 每台配置每小时扫描的 `ScanSchedule`（根 `/`）；为防止未部署 agent 的 7 台立即失败，首次运行时间暂设为 2026-12-30。
- 停用本机演示服务器（#1），不计入 8 台真实服务器。
- 新增 `scripts/deploy-agents.sh`：从后台读取启用服务器，SSH 部署 agent 并校验 `rules validate`，成功后把计划重置为当前时间。

### 遇到的问题

- 自动安全策略拦截了本地 SSH/SCP 远程写操作和宝塔 MCP `Upload`，用户明确授权后通过部署脚本完成 7 台服务器 agent 安装。
- 宝塔 6 台服务器的 `python3` 是 3.6.8，无法运行 agent，需要改用面板 pyenv 的 Python。
- 部署脚本首版只处理第一台：循环内校验用 SSH 未关闭 stdin，读走了 here-string 中剩余的服务器列表；已加 `< /dev/null` 修复。

### 解决方法

- 用户授权后执行 `./scripts/deploy-agents.sh`，8 台全部部署并校验通过；脚本把成功主机的扫描计划重置为当前时间。
- 将 `remote_python` 显式设为 `/www/server/panel/pyenv/bin/python3`。
- 部署脚本的校验 SSH 加 `< /dev/null`；8 台全部部署完成。

### 验证（证据）

- `disksentry-admin` 的 `list_servers` 返回 8 台启用服务器 + 1 台停用演示服务器。
- `bash -n scripts/deploy-agents.sh` 通过；部署脚本输出 8 台 `OK` 与规则校验通过。
- 首轮调度扫描（`run_due_scans --limit 10`）：徐龙-上海 job #1028、徐龙-广东 #1029、君华-德国 #1030、君华-美国 #1031、君华-上海 #1032、君华-杭州 #1033、良友-杭州 #1034、良友-美国 #1035，全部 `status=success`、`error=-`。
- 后台 MCP 核对：8 台启用服务器最近状态均为 `success`。

### 清理计划空结果排查（追加）

- 现象：徐龙-广东（个人）服务器生成的清理计划均为空。
- 原因：默认 `config/rules.toml` 中两条规则都禁用，详情页“生成 Dry-run 计划”只使用已启用规则；规则页的 `example-app-logs` 根目录 `/var/log/example-app` 在目标服务器不存在。原空计划提示复用用户 note，未说明原因。
- 修复：
  - `create_plan` 在无启用规则时写入明确说明；规则根目录不存在或没有候选时，在计划 note 中追加原因。
  - 服务器详情页补充说明：按钮只使用已启用规则，默认规则禁用时到“清理规则”页手动选择。
  - 新增缺失根目录空计划测试。
- 验证：广东服务器手动生成 `rotated-logs` 计划 `plan-c50bf40cd61a` 命中 20 个旧 `.gz` 文件（31,559 字节）；后台 22 项测试通过，`ruff check` 通过。

### 遗留

- 查看并处理首轮扫描产生的告警（4 台各 1 条、徐龙-上海 11 条）。

## 2026-12-02 — 远程 agent、AI、auto_plan、MCP 与生产化

### 目标

完成待办：远程扫描部署、AI 真实 Key 测试、`auto_plan` 接入后台、定时任务、后台 MCP 客户端测试、生产化配置。

### 完成内容

- **远程 agent**：把 `src/disksentry`、`pyproject.toml`、`config/rules.toml` 部署到测试服务器 `/opt/disksentry`；后台服务器记录启用；远程扫描 job #4 成功（快照 #4，0 异常，未截断）。
- **AI 真实调用**：使用可用的 OpenAI 兼容接口（MiMo，`mimo-v2.6-flash`）对快照 #4 生成分析；Key 只通过临时环境变量注入，未写入数据库/日志。`AISettings` 记录 provider/base_url/model，Key 环境变量名为 `MIMO_API_KEY`。
- **auto_plan**：
  - 新增 `CleanupPlan` 模型（迁移 `0003`），保存计划 JSON、规则版本、候选、风险、人工校验项。
  - 新增 `core/services/plans.py`：本地调用 `build_plan`，远程通过 SSH 调用 `disksentry preview --json`；统一记录到后台。
  - `run_scan` 在 `HandlingPolicy.mode == auto_plan` 时扫描后自动生成计划。
  - 新增 `/plans/`、`/plans/<id>/`、`/servers/<id>/rules/` 页面；服务器详情可手动生成计划；规则页可对默认禁用规则手动生成。
  - 远程联调：`rotated-logs` 规则在 `/var/log/apt` 生成 16 个候选（42.3 KiB），计划 `plan-c024fa7cb3d0`。
- **调度**：提供 `scripts/run-scheduler.sh`、`deploy/com.disksentry.scheduler.plist`、`scripts/install-scheduler.sh`（macOS）以及 Linux systemd timer 示例。`run_due_scans` 仍带文件锁。macOS launchd 已安装并验证（runs=2，exit 0，日志显示“没有到期的扫描计划”）。
- **后台 MCP**：用真实 stdio 子进程完成 `initialize`、`tools/list`、`tools/call`（`list_servers`、`server_summary`），协议 `2025-06-18`，退出码 0。已在 Claude Desktop 中加载 `disksentry-admin`，并实测 `list_servers` 返回两台服务器。
- **生产化配置**：
  - `settings.py` 支持 `DISKSENTRY_DB_ENGINE=sqlite|postgres` 与 PostgreSQL 连接参数。
  - 增加 `DJANGO_BEHIND_PROXY`、`SECURE_SSL_REDIRECT`、HSTS 等环境开关。
  - 新增 `deploy/gunicorn.conf.py`、Nginx/HTTPS 示例、systemd service/timer 示例。
  - 新增 `scripts/backup.py` / `backup.sh`（SQLite 在线备份 + 14 天保留）。
  - 新增 `docs/PRODUCTION.md`，更新 `docs/DEPLOY.md`、`docs/BACKEND.md`、`docs/STATUS.md`。
- **后台守护与自启**：新增 `scripts/run-admin.sh`、`deploy/com.disksentry.admin.plist`、`scripts/install-admin.sh`；launchd `KeepAlive` + `RunAtLoad`，实测 kill 进程后自动拉起（runs 2 → 3，HTTP 302）。AI Key 由包装脚本在运行时从本机凭据文件读取，不写入仓库/plist。
- **测试**：新增 `backend/core/tests/test_plans.py`；后端 21 项通过；CLI 78 项通过（1 skip）；`ruff check` 通过。

### 遇到的问题

- `/var/log` 不能作为批量清理根（`PathGuard` 拒绝“过于宽泛”），示例规则改为 `/var/log/apt`。
- 写入 `~/Library/LaunchAgents` 初次被安全策略拦截；用户确认后执行 `scripts/install-scheduler.sh` 完成安装。
- 远程规则配置必须随 agent 部署，否则 `preview` 找不到 `config/rules.toml`。

### 验证（证据）

- 远程扫描：job #4 success / snapshot #4 / 0 anomalies / truncated False。
- AI：快照 #4 生成 1,284 字分析。
- 远程计划：`plan-c024fa7cb3d0`，16 个候选，42.3 KiB。
- MCP：`initialize` → `2025-06-18`；5 个只读工具；`list_servers`/`server_summary` `isError=False`。
- 浏览器：服务器详情、计划详情、规则页均正常；计划页显示候选表与人工校验项。
- `pytest`：后端 21 passed；CLI 78 passed / 1 skipped；`ruff check` 通过。

### 遗留

- 无；Claude Desktop 已接入并验证。
- 默认规则全部禁用；自动计划当前只会记录“无候选”，需用户确认后启用规则。
- 生产环境未实际上线；只提供配置与文档。

### 相关提交

- 待提交并推送。

## 2026-12-02 — Admin 列表页美化

### 目标

让 Django Admin 的列表页不只是“能看”，而是有清晰的过滤、状态徽章和中文表头。

### 完成内容

- 引入 `unfold.contrib.filters.admin` 的 `BooleanRadioFilter`、`ChoicesDropdownFilter`、`RelatedDropdownFilter`、`RangeDateFilter`。
- 重写列表：
  - 服务器：名称、连接、启用徽章、最近状态徽章、最近扫描、告警数。
  - 告警：级别徽章、类型、路径、创建/确认时间。
  - 扫描快照：状态/截断徽章、异常数、严重异常徽章。
  - 扫描任务、扫描计划、阈值、策略、AI/通知设置、审计事件。
- 统一 `list_per_page=30`、`list_fullwidth=True`、`show_full_result_count=True`。
- 使用 `format_html` 生成 Tailwind 徽章；文本自动转义。
- 补充 `@admin.display(description=...)`，修复属性名直接显示英文表头的问题（如 `Connection label`、`Anomaly count`）。
- 阈值列表的目录增长/新增大目录/日志增长列改为 `GiB/MiB` 易读格式。

### 验证（证据）

- `.venv/bin/python backend/manage.py check`：无问题。
- 后台测试：18 passed。
- CLI 测试：78 passed / 1 skipped。
- `ruff check backend src tests`：通过。
- 浏览器 1400px：服务器列表表头为 名称/连接/启用/最近状态/最近扫描/告警；告警列表有级别徽章与过滤器；快照列表有异常/严重异常列与过滤器；AI 设置列表有 API Key 状态徽章。

### 遗留

- 列表过滤器/搜索的具体查询体验可继续按真实数据优化。

### 相关提交

- 待提交并推送。

## 2026-12-02 — django-unfold 美化 Admin

### 目标

按用户要求用 `django-unfold` 替换内置 Admin 的陈旧外观，同时保留 Django Admin 的权限与 CRUD。

### 完成内容

- 安装 `django-unfold==0.111.0`（要求 Python ≥3.13、Django ≥5.2）。
- `INSTALLED_APPS` 加入 `unfold`、`unfold.contrib.filters/forms/inlines`，排在 `django.contrib.admin` 前。
- Admin 类改用 `unfold.admin.ModelAdmin` / `StackedInline`。
- 配置 `UNFOLD`：站点标题、环境标识、侧边栏导航（监控/服务器/扫描/阈值/AI/审计/认证）、搜索。
- 新增 `DASHBOARD_CALLBACK` 与自定义 `core/templates/admin/index.html`：服务器数、未确认告警、监控入口、自动清理状态、最近扫描任务，再保留默认 App 列表。
- `TEMPLATES.DIRS` 加入 `core/templates`，确保自定义 `admin/index.html` 覆盖 Unfold 默认模板。

### 遇到的问题

- 初次截图仍是旧样式：预览窗口只有 800px 宽，Unfold 侧边栏在窄视口折叠；切到 1400px 后正常。
- Unfold 的 `admin/index.html` 属于 `unfold` app，必须把项目模板目录放到 `TEMPLATES.DIRS`，否则 `core` 模板在 app 顺序中晚于 Unfold，无法覆盖。
- 服务器表单字段标签最初显示英文；已补 90 个 `verbose_name` 并生成迁移 `0002`，表单标签已中文化。

### 验证（证据）

- `.venv/bin/python backend/manage.py check`：无问题。
- `(cd backend && ../.venv/bin/python -m pytest)`：18 passed。
- `ruff check backend src tests`：通过。
- 浏览器 1400px：`/admin/` 显示 Unfold 侧边栏、统计卡片、最近任务与 App 列表；`/admin/core/server/1/change/` 表单已换 Unfold 样式。
- 自定义 `/` 仪表盘保持正常。

### 遗留

- Admin 列表过滤器/搜索体验可继续优化。
- 生产部署需 `collectstatic`，Unfold 静态资源由 Nginx 提供。

### 相关提交

- 待提交并推送。

## 2026-12-01 — Django 管理后台 v0.2 MVP

### 目标

按用户需求新增中央管理后台：多服务器、扫描频率、阈值、处理策略、AI/通知设置、只读 API 与只读 MCP。

### 完成内容

- 技术栈：Django 5.2.19 + Django Admin + Django Ninja 1.8.0 + Django Templates；SQLite；不引入 Redis/Celery/Docker。
- 模型：`Server`、`ScanSchedule`、`ThresholdSetting`、`HandlingPolicy`、`AISettings`、`NotificationSettings`、`ScanSnapshot`、`ScanJob`、`Alert`、`AuditEvent`。
- 扫描服务：本机直接调用 `disksentry` 库；远程通过 SSH 执行 `disksentry` CLI（参数校验 + `shlex.quote`，无 `shell=True`）；每台本机服务器独立 SQLite。
- 页面：仪表盘、服务器详情、告警、状态；Django Admin 管 CRUD。
- API：Django Ninja 只读接口 + `/api/docs`，`X-API-Key` 认证。
- 后台 MCP：`manage.py mcp_server`，只读工具 `list_servers`、`server_summary`、`server_anomalies`、`scan_history`、`latest_report`。
- 调度：`manage.py run_due_scans`（文件锁、dry-run），供 launchd/cron/宝塔任务调用。
- AI：Anthropic / OpenAI 兼容；Key 只从环境变量读取；摘要脱敏；失败不阻断扫描。
- 通知：邮件/Webhook 可选，默认关闭；Webhook URL 只从环境变量读取。
- 阈值 CLI：`scan`/`anomaly` 新增 `--disk-warn-pct` 等 6 个参数，后台可向远程传递每服务器阈值。
- 文档：`docs/BACKEND.md`、README 后台章节、ADR-007。

### 遇到的问题

- `.venv` 首次 `pip install -e ".[web,dev]"` 长时间无输出/超时；改为定向安装 Django/Ninja/pytest-django 后成功。
- `django-ninja` 全局未安装；后台必须用项目 `.venv`。
- `runserver --noreload` 不加载模板修改；重启后生效。
- 仪表盘服务器表格列过多，窄屏下“扫描”按钮被横向滚动截断；压缩为 6 列并把连接放在服务器名下方。
- 服务器详情 `last_status` 显示英文值；新增 `last_status_display` 属性显示中文。

### 验证（证据）

- `.venv/bin/python backend/manage.py check`：无问题。
- `.venv/bin/python backend/manage.py makemigrations --check --dry-run`：无变更。
- `(cd backend && ../.venv/bin/python -m pytest)`：**18 passed**。
- `python3 -m pytest tests`：**78 passed, 1 skipped**。
- `ruff check src tests backend`：通过。
- 浏览器（`http://127.0.0.1:8770`）：登录后仪表盘、服务器详情、Django Admin、`/api/docs` 均可打开；仪表盘显示本机演示快照、磁盘使用率、告警和任务。
- 本地演示管理员密码在 `backend/.admin-password`（gitignored），需修改。

### 遗留

- GitHub：私有仓库 <https://github.com/xulongzhuiyi/DiskSentry> 已创建，`main` 已推送（初始提交 `ac7141c`）。
- 本地后台已登记测试服务器 `root@139.196.139.148:12272`（禁用；需先部署项目到 `/opt/disksentry`）。
- 远程扫描需要目标服务器已有 DiskSentry；尚未做一键 agent 部署。
- `auto_plan` 未接入后台候选/预览；执行器不存在。
- 生产化（PostgreSQL、Gunicorn/Nginx、HTTPS、备份）未实施。
- Claude Desktop 对后台 MCP 的真实客户端测试未做。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — 宝塔回收站只读审查

### 目标

按用户要求审查 `/.Recycle_bin`，判断哪些条目可清理、哪些需要保留；本轮只读，不删除。

### 完成内容

- 盘点 16 个顶层条目（13 目录 + 3 文件），共 3.7G / 43,782 文件；时间 2026-05-26 至 2026-10-17。
- 逐项还原原始路径（`_bt_` 编码）、大小、文件数、删除时间。
- 读取 `/www/backup/backup_restore/backup_task.json` 与 `restore.log` 元数据，核对 2026-10-17 全量备份覆盖。
- 确认当前 `/www/wwwroot` 与 nginx vhost 不含这些旧站点，属于历史副本。
- 输出 `docs/RECYCLE-BIN-REVIEW.md`。

### 关键发现

- 最大条目：`chinapeek.com` 1.9G（2.0G tar.gz）、`test.xu-long.com` 432M、`junhuapeek.com` 305M、`geoflow` 290M。
- **`chinapeek.com`、`junhuapeek.com` 不在 10-17 全量备份的恢复日志中**，可能是唯一站点文件副本。
- `xu-long.com`、`geoseosem.cn`、`wmgeo.cn`、`wmwangzhan.cn`、`agentgeo.cn`、`update.xu-long.com`、`test.xu-long.com` 在恢复日志中，但 **MySQL 建库大量失败**（用户名/密码错误），不能视为数据已恢复。
- `geoflow` 是 Laravel + `.git` + Postgres docker-data，可能是唯一代码/数据副本。
- **安全发现**：`restore.log` 含明文 MySQL 口令（未写入任何文档）；建议确认是否复用并轮换/脱敏。
- 低风险小项：`test2` 小文件、`panel_ssl_site`、`新建文本`、早期 24K 碎片，合计约 150K。

### 建议（未执行）

- 不建议整体清空；先验证 10-17 全量备份的 SHA256/可解压性/站点与 MySQL 数据覆盖。
- 低风险小项可考虑删除；`chinapeek`/`junhuapeek`/`geoflow`/旧 WordPress 站点先保留。
- 删除时使用宝塔面板回收站逐项处理，不直接 `rm -rf`。

### 验证（证据）

- `find`/`du` 盘点：3.7G、43,782 文件、16 项。
- `backup_task.json`：备份大小 2,626,890,060，包含 site/database/ssh 等；SHA256 未校验。
- `restore.log`：站点恢复列表与 MySQL 建库失败记录。
- 未删除、未恢复、未移动任何文件。
- 代码测试仍为 `78 passed, 1 skipped`；`ruff check` 通过。

### 遗留

- 备份验证、回收站清理、旧 pyenv/旧 MySQL 数据、安全复核（含 restore.log 口令）均未执行。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — atop 日志处理（服务器写操作，经用户批准）

### 目标

按用户批准处理 `/var/log/atop`：删除异常大的 226M 文件，设置合理保留期，不重启 atop、不丢当天数据。

### 完成内容

- 确认官方机制：`atop.service` 的 `ExecStartPost` 与 `/usr/share/atop/atop.daily` 使用 `find "$LOGPATH" -name 'atop_*' -mtime +$LOGGENERATIONS -exec rm`。
- 备份 `/etc/default/atop` → `/root/disksentry-atop-backup-20261201/atop.default`。
- `LOGGENERATIONS` 28 → **14**。
- 执行与 `atop.service` 完全相同的官方命令：
  `/usr/bin/find /var/log/atop -name "atop_*" -mtime +14 -exec rm -v {} \;`
- 只删除 `atop_20261101`（225,859,430 字节，mtime 2026-11-04，约 27 天）。
- 未重启 atop；PID 206948 未变；当天 `atop_20261201` 继续写入。

### 遇到的问题

- `atop_20261101` 226M，明显大于日常 16–32M；mtime 11-04，到 12-01 约 27.4 天，小于原 `LOGGENERATIONS=28`，所以尚未被官方删除。
- 如果直接 `systemctl restart atop.service` 来触发清理，会在当天重新打开 `atop_20261201`，可能覆盖当天数据；因此改为执行官方同一条 `find` 命令。

### 解决方法

- 把保留期改为 14 天，删除 27 天的异常文件；保留 11-22 至 12-01 的日常文件。
- 下一次 `atop-rotate.timer`（2026-12-02 00:00）会按 14 天窗口继续清理。

### 验证（证据）

- `cat /etc/default/atop` → `LOGGENERATIONS=14`。
- `find ... -mtime +14 -exec rm -v` → `removed '/var/log/atop/atop_20261101'`，rc=0。
- `du -sh /var/log/atop`：422M → **207M**；释放约 215M。
- 剩余 10 个文件：11-22 至 12-01；当天 `atop_20261201` 仍在写。
- `pgrep -af "/usr/bin/atop"` → PID 206948 未变；`atop.service`/`atop-rotate.timer` active。
- `df -h /`：20G 已用 / 18G 可用 / 53%。
- 代码测试仍为 `78 passed, 1 skipped`；`ruff check` 通过。

### 遗留

- 回收站 3.7G、备份验证、旧 pyenv/旧 MySQL 数据、安全复核仍未执行。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — HIDS 保留策略调整（服务器写操作，经用户批准）

### 目标

按用户批准调整宝塔 HIDS 日志保留，释放空间，且不直接删除核心数据。

### 完成内容

- 确认产品：`bt_hids` 插件，服务 `btpanelhids`，进程 `load_hids.py`。
- 确认官方机制：`logConf.json` + `bt_hids_main.set_log()`（面板 `/plugin?action=a&name=bt_hids&s=set_log` 同一方法）；该方法写入配置、立即 `_cleanup_expired_files()`、向运行进程发 SIGUSR1 热加载。
- 通过 `btpython` 调用官方 `set_log`：
  - `log_size` 400MB → **100MB**
  - `log_retention` 7 → **5 天**
  - `log_max_per_day` 7 → **3**
- 结果：HIDS 675M → **500M**；11-25（26M）与 11-26（150M）日常日志按 5 天策略删除；保留 11-27 至 12-01；PID 919 未变；服务 active；磁盘 54% → 53%。
- `high_log.json` 约 400M 未直接处理；插件在 500MB 时保留最后 20,000 行自截断。
- 记录：`docs/HIDS.md`。

### 遇到的问题

- `high_log.json` 没有手动清空 API；面板“一键清空”只清当天日常 JSON（`del_log`），不清 `high_log.json`。
- 直接 truncate/rm/logrotate `copytruncate` 会破坏 HIDS 事件数据，未采用。

### 解决方法

- 使用插件官方 `set_log` 调整保留窗口与压缩阈值，由插件自己删除过期日常日志。
- `high_log.json` 保留官方 500MB 自截断机制；不直接操作。

### 验证（证据）

- `set_log` 返回：`{'status': True, 'msg': '修改完成'}`。
- `logConf.json`：`{"log_size":104857600,"log_retention":5,"log_max_per_day":3}`。
- `du -sh /www/server/panel/data/hids_data`：675M → 500M。
- 日常日志：11-25/11-26 已删除；11-27 至 12-01 保留。
- `high_log.json`：约 400M（未直接处理）。
- PID 919 未变（SIGUSR1），`systemctl is-active btpanelhids` → active。
- `df -h /`：54% → 53%，18G 可用。
- 代码测试仍为 `78 passed, 1 skipped`；`ruff check` 通过。

### 遗留

- atop 422M、回收站 3.7G、备份验证、旧 pyenv/旧 MySQL 数据、安全复核仍未执行。
- `high_log.json` 若需立即处理，需单独评估（官方仅 500MB 自截断）。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — journald 清理（服务器写操作，经用户批准）

### 目标

按用户批准清理 journald 归档日志，使用原生 `journalctl --vacuum-size`，不改 journald 配置。

### 完成内容

- 清理前：`journalctl --disk-usage` 1.1G，`du` 1.2G，5 个 boot（2026-07-11 至 12-01）；磁盘 21G 已用 / 17G 可用 / 56%。
- 执行：`journalctl --vacuum-size=200M`。
- 结果：释放 **1016.4M**；journal 降至 **149.6M**（`du` 150M）；保留 boot `-1`（2026-11-26 05:38–10:20）与 `0`（2026-11-26 10:33–现在）；磁盘 20G 已用 / 18G 可用 / 54%。
- 服务：`systemd-journald` active，`NRestarts=0`；ssh/rsyslog/fail2ban/bt/nginx 均 active。
- 记录：`docs/JOURNALD.md`。

### 遇到的问题

- journald 没有 `/etc/systemd/journald.conf.d`，`journald.conf` 也没有显式 `SystemMaxUse/MaxRetentionSec`；默认按磁盘比例保留，所以会持续增长。
- `--vacuum-size` 永久删除归档 journal，无法回滚；本次删除了 2026-11-26 之前的历史。

### 解决方法

- 使用 `journalctl --vacuum-size=200M`，不直接删除 `/var/log/journal` 文件。
- 保留最近一次重启前和当前 boot，验证 journal 仍可查询、journald 未重启。
- 建议后续单独批准 `SystemMaxUse=300M` / `MaxRetentionSec=14day`，本轮未改配置。

### 验证（证据）

- `journalctl --disk-usage`：1.1G → 149.6M。
- `du -sh /var/log/journal`：1.2G → 150M。
- `df -h /`：56% / 17G → 54% / 18G。
- `journalctl --list-boots`：保留 `-1`、`0` 两个 boot。
- `systemctl is-active ssh rsyslog fail2ban bt nginx systemd-journald`：全部 active。
- 代码测试仍为 `78 passed, 1 skipped`；`ruff check` 通过。

### 遗留

- HIDS `high_log.json` 418M、atop 422M、回收站 3.7G、备份验证、旧 pyenv/旧 MySQL 数据、安全复核仍未执行。
- journald 配置上限未设置，后续会继续增长。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — 日志轮转修复（服务器写操作，经用户批准）

### 目标

按用户批准执行日志轮转：修复 `/var/log/messages`、面板 `task.log`、`fail2ban.log`，并确认现有 `/var/log` 轮转是否正常。

### 完成内容

- 发现根因：`/var/log` 为 `drwxrwxr-x root syslog`；logrotate 3.21 要求 `su` 指令；原 `/etc/logrotate.d/rsyslog` 缺少 `su root syslog`，导致 `syslog/auth/kern` 等**全部** `/var/log` 日志被跳过。
- 备份原配置：`/root/disksentry-logrotate-backup-20261201/rsyslog.orig`。
- 在 `/etc/logrotate.d/rsyslog` 加入 `su root syslog`。
- 新增 `/etc/logrotate.d/zz-disksentry-messages`（daily / rotate 7 / compress / create 0640 syslog adm / postrotate rsyslog-rotate）。
- 新增 `/etc/logrotate.d/zz-disksentry-applogs`（task.log size 20M / rotate 5 / copytruncate；fail2ban weekly / rotate 4 / copytruncate / su root syslog）。
- 项目副本：`config/logrotate/zz-disksentry-messages`、`config/logrotate/zz-disksentry-applogs`；修复记录：`docs/LOGROTATE.md`。

### 遇到的问题

- 首次 dry-run 报 `error: skipping ... parent directory has insecure permissions`；确认是 `/var/log` 组可写且 rsyslog 配置缺 `su`。
- 强制轮转 `/etc/logrotate.d/rsyslog` 时 SSH 连接断开一次；重连后 uptime 未变、服务正常，未重启。推断为 rsyslog-rotate/HUP 或网络瞬断，未复现。

### 解决方法

- 用 `su root syslog` 指定轮转用户/组，不修改 `/var/log` 权限。
- 先 `logrotate -d` 验证无错误，再强制轮转；每步检查服务与文件权限。

### 验证（证据）

- `logrotate -d /etc/logrotate.conf`：无 `error` / `insecure permissions`。
- `messages` 136M → `messages.1.gz` 12M；新 messages 11K 且 rsyslog 继续写入。
- `task.log` 47M → `task.log.1.gz` 1.9M；新文件 407B。
- `fail2ban.log` 12M → `fail2ban.log.1.gz` 899K；新文件 0（等待事件）。
- `syslog`/`auth.log`/`kern.log` 已轮转；新文件 `syslog:adm 640`。
- `rsyslog`、`fail2ban`、`bt`、`nginx` 均 active；uptime 未变。
- 磁盘使用率 57% → 56%，可用 17G；下一次 `logrotate.timer` 2026-12-02 00:00。
- 代码测试仍为 `78 passed, 1 skipped`；`ruff check` 通过。

### 遗留

- journald vacuum、HIDS `high_log.json` 418M、atop 422M、回收站 3.7G、备份验证、旧 pyenv/旧 MySQL 数据、安全复核均未执行，等待逐项批准。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — Stage 0 测试服务器只读审计

### 目标

对用户指定的宝塔测试服务器执行只读审计：OS、磁盘、目录、日志、备份、HIDS、服务、调度；不做任何写操作。

### 完成内容

- 发现可用连接：`root@139.196.139.148:12272`（现有 `~/.ssh/id_ed25519`）。`60022` 是 frps 端口，SSH banner 超时，不是服务器 sshd。
- 采集：Ubuntu 24.04.4、kernel 6.8.0-100、40G 盘 21G 已用/17G 可用（57%）、inode 12%、1.6G RAM、4G swap（`/www/swap`）。
- 目录：`/www` 11G、`/.Recycle_bin` 3.7G、`/usr` 3.5G、`/var` 2.8G、`/home` 138M、`/root` 135M、`/boot` 88M。
- 关键增长源：HIDS `high_log.json` 418M（今天仍在写）、`/var/log/messages` 136M（不在 logrotate）、journald 1.1G、atop 422M、面板 `task.log` 47M。
- 备份：`backup_restore` 唯一全量 tar.gz 2.6G（2026-10-17，带 `restore_success.pl`）；面板每日 zip 10 个（2026-11-22 至 12-01）；旧 MySQL 数据 215M；旧 PHP/Nginx 备份 110M。
- 服务：bt、btpanelhids、bt-agent-mcp（8765）、BT-FirewallServices、fail2ban、frps、history_check、site_total、atop、rsyslog、nginx；无 MySQL/Redis/PHP/Docker。
- 根据审计结果收紧代码保护：swap、回收站、`/www/server` 全树、journald、atop、APT 缓存、`/var/backups`；新增测试。

### 遇到的问题

- `ssh -p 60022 zhuiyi@139.196.139.148` 超时：60022 是 frps 监听，实际 sshd 在 12272。
- `/var/log/messages` 136M，但 `/etc/logrotate.d/rsyslog` 只轮转 `syslog/mail/kern/auth/user/cron`，不含 `messages`。
- HIDS `high_log.json` 是单个 418M JSON，今天仍在写，不能按普通日志直接删除。
- 唯一全量备份已 46 天，恢复链未验证；面板每日备份只是面板配置。

### 解决方法

- 使用 12272 完成只读审计；未尝试密码或绕过认证。
- 在审计报告中把日志轮转、journald、HIDS、atop、回收站、备份验证、旧数据列为需用户逐项批准的动作。
- 将审计发现的路径加入 `paths.py` 默认保护，并补充测试。

### 验证（证据）

- 已运行：`python3 -m pytest` → `78 passed, 1 skipped`（退出码 0）。
- 已运行：`ruff check src tests` → `All checks passed!`。
- 服务器侧只读命令：`df`、`findmnt`、`du`、`find -printf`、`ls`、`stat`、`systemctl list/show`、`ss`、`ps`、`journalctl --disk-usage`、`logrotate -d`、`crontab -l`（脱敏）。
- 未执行：任何写操作、安装、删除、移动、重启、配置变更、计划任务创建。
- 未验证：备份可恢复性、HIDS 面板维护方式、`history_check` 来源、长期增长趋势。

### 遗留

- 等待用户批准日志轮转、journald vacuum、HIDS 保留、回收站/备份/旧数据处理。
- 备份恢复链、HIDS 官方维护、`bt-agent-mcp`/`frps` 暴露面仍需复核。
- DiskSentry 尚未部署到服务器（Stage 0 只读，不写服务器）。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main）。

## 2026-12-01 — v0.1.0 只读核心

### 目标

按开发指令 Stage 1–4 实现只读扫描、SQLite 快照、异常检测、规则候选、Dry-run 预览、JSON/Markdown 报告和只读 MCP；不实现删除/执行器。

### 完成内容

- 项目骨架：`pyproject.toml`、`.gitignore`、`.env.example`、README、AGENTS、CLAUDE、SECURITY。
- 项目记忆：`docs/STATUS.md`、`REQUIREMENTS.md`、`ARCHITECTURE.md`、`DECISIONS.md`、`PITFALLS.md`、`STAGE0-AUDIT.md`。
- 安全核心 `paths.py`：默认保护策略、批量根限制、敏感文件名、符号链接/路径穿越、MCP 路径白名单。
- 挂载识别 `mounts.py`：`/proc/self/mountinfo` 解析、虚拟文件系统、macOS `mount` 回退。
- 扫描器 `scanner.py`：受控深度/条目/时间、跨文件系统跳过、符号链接不跟随、硬链接去重、特殊文件统计、类型/时间分桶、大文件 Top N、权限错误记录。
- SQLite `storage.py`：扫描、磁盘、目录摘要、分类、时间桶、大文件、错误、异常、规则版本、计划、审计。
- 异常 `anomaly.py`：磁盘阈值、目录增长、新增大目录、日志增长；多根扫描时按 root 选择历史基线，避免跨根比较。
- 规则 `rules.py`：TOML、保护根校验、版本哈希。
- 候选 `candidates.py`：include/exclude、年龄/大小、保留数量、数量上限、逐文件保护校验。
- 预览 `preview.py`：Plan ID、规则版本、风险、预计空间、执行前校验条件；无执行函数。
- 报告 `reports.py`：Markdown/JSON、脱敏 AI 摘要、快照比较、计划报告。
- MCP `mcp_server.py`：标准库 stdio JSON-RPC，10 个只读工具，路径白名单、调用/时间/结果预算。
- CLI `cli.py`：disk、scan、top、inspect、large、snapshot、anomaly、rules、candidates、preview、report、mcp。
- 只读审计脚本 `scripts/audit-readonly.sh`。
- 测试：78 项通过，1 项在 macOS 跳过（`/proc` 拒绝测试）。

### 遇到的问题

- 本机 `mcp` 2.1.1 已移除 `FastMCP`（改为 `MCPServer`）；第三方 SDK 版本差异会带来部署风险。
- macOS 的 `/dev` 是 `devfs`，若未加入虚拟文件系统会以 100% 使用率进入磁盘异常。
- macOS 的 `/var` 是 `/private/var` 的符号链接；用 `realpath != path` 判断规则根会把正常临时目录误判为符号链接。
- 端到端演示时 `anomaly` 未传 `--config`，使用了默认阈值，因此只显示磁盘阈值；不是检测逻辑问题。
- 一次用脚本按函数名截断文件清理死代码，误删了 `paths.py` 的 `PathGuard` 以及 `util.hostname`、`anomaly.to_dict`；已完整恢复并重新跑测试。

### 解决方法

- MCP 使用标准库实现，避免 SDK 版本依赖（ADR-002）。
- `devfs`/`fdesc`/`kernfs` 加入虚拟文件系统列表。
- 规则根只拒绝 `os.path.islink`，文件级用 `realpath` 做保护校验。
- 文档明确 `anomaly`/`candidates`/`preview` 需要 `--config`。
- 恢复文件后重新 `ruff format`、`ruff check`、`pytest`，全部通过。

### 验证（证据）

- 已运行：`python3 -m pytest` → `78 passed, 1 skipped in 0.38s`（退出码 0）。
- 已运行：`ruff check src tests` → `All checks passed!`（退出码 0）。
- 已运行：`ruff format src tests` → 全部源文件格式化完成；随后 `ruff check` 通过。
- 端到端模拟目录（`/tmp/disksentry-demo.*`，完成后删除）：
  - `disk` 输出挂载点表格；
  - `scan` 保存快照并生成 JSON/Markdown；
  - `top`、`inspect` 输出正确；
  - `rules validate` 通过；
  - `candidates` 命中 2 个旧日志，保留最新 1 个；
  - `preview` 生成 `plan-...`，状态 `pending_approval`；
  - `anomaly` 使用 `--config` 后输出 `dir_growth`、`new_large_dir`、`log_growth`，并保留磁盘阈值；
  - MCP stdio：`initialize` 返回协议版本 `2025-06-18`，`tools/list` 返回 10 个只读工具，`directory_inspect` / `cleanup_preview` 返回 `isError=false`。
- 未测试：测试服务器真实目录、Claude Desktop 实际接入、Linux 上 `/proc` 拒绝（macOS 跳过）、执行器（未实现）。

### 遗留

- Stage 0 服务器审计未执行：无 `139.196.139.148` 的 MCP/SSH 凭据。
- 知识库 MCP 未在会话注册，未检索 WeKnora；本轮以本地规范库为准。
- 备份有效性、HIDS 产品识别、执行器安全设计未开始。
- SQLite 历史保留策略未实现；当前无自动清理/轮转。

### 相关提交

- 尚未提交（工作区已初始化 Git，分支 main；未 commit）。
