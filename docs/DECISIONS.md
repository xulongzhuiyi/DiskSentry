# 项目决策记录

> 状态：Proposed / Accepted / Rejected / Deprecated / Superseded

## ADR-001：Python 标准库 + SQLite，零运行时依赖

日期：2026-12-01
状态：Accepted

### 背景

项目要求轻量、依赖少、易启停、易卸载，服务器环境不确定，不应因第三方库版本导致不可运行。

### 备选方案

- A：Python 标准库 + SQLite（`sqlite3`、`os.scandir`、`statvfs`、`tomllib`、`json`）。
- B：`psutil` + `pyyaml` + 现成目录扫描库。
- C：Go/Rust 单二进制。

### 决定

选择 A。运行时零第三方依赖；开发测试使用 pytest，静态检查使用 ruff（可选）。

### 原因

- 标准库足够覆盖元数据读取、SQLite、TOML 读取、JSON/Markdown 输出。
- 避免在服务器安装依赖；降低供应链与版本风险。
- 审计面小，代码可读。

### 被否决方案

- B：增加安装与版本维护成本，收益有限。
- C：开发迭代与现有 Python 生态不一致，且当前不需要单二进制分发。

### 后续影响

- 解析 `/proc/self/mountinfo`、MCP stdio 协议、TOML 配置均由本项目实现，需要测试覆盖。
- 若未来需要更复杂能力（如跨平台 ACL、文件锁），再单独评审依赖。

## ADR-002：MCP 使用标准库 JSON-RPC over stdio

日期：2026-12-01
状态：Accepted

### 背景

需要为 Claude Desktop 提供只读 MCP；官方 SDK 版本 2.x 已把 `FastMCP` 改名为 `MCPServer`，服务器端环境未必安装，且第三方 SDK 在本项目中只用于协议编解码。

### 备选方案

- A：官方 `mcp` SDK（`MCPServer` / 旧 `FastMCP`）。
- B：标准库实现最小 stdio JSON-RPC MCP（`initialize`、`tools/list`、`tools/call`、`ping`）。
- C：HTTP/SSE 服务。

### 决定

选择 B。实现协议版本 `2024-11-05` / `2025-03-26` / `2025-06-18` 的协商，只暴露工具能力。

### 原因

- 零依赖，部署简单；协议面可控；无网络监听，默认安全。
- 工具数量固定，不需要 SDK 的高级特性（资源、提示、采样）。

### 被否决方案

- A：增加依赖与版本兼容风险；SDK 2.x 变更较大。
- C：需要端口、认证、TLS 与网络边界设计，当前阶段不必要且风险更高。

### 后续影响

- 需要在 Claude Desktop 实测并记录兼容性。
- 若未来需要 Streamable HTTP，需单独做网络安全设计并获批。

## ADR-003：默认不保存全盘文件清单

日期：2026-12-01
状态：Accepted

### 背景

全盘文件清单会让 SQLite 快速膨胀，并可能保存敏感文件名；需求只要求摘要、趋势和异常。

### 决定

快照只保存：磁盘摘要、深度/大小阈值内的目录摘要、分类统计、时间桶、大文件 Top N、异常、错误。文件级记录只在候选/预览时按需、限时、限量生成。

### 后续影响

- 目录增长检测依赖目录摘要；若目录不在保存范围，只能通过重新扫描比较。
- 计划条目会保存精确路径（用于未来执行器校验），但只保存候选文件，不保存全盘。

## ADR-004：保护路径硬编码，配置只能加不能减

日期：2026-12-01
状态：Accepted

### 背景

`/www/cache/wpcache`、`/www/wwwroot`、MySQL/Binlog、HIDS、备份、证书、SSH/配置必须由代码强制保护，不能被规则或 AI 覆盖。

### 决定

`src/disksentry/paths.py` 中定义不可移除的 `DEFAULT_POLICIES`；配置文件只能追加 `extra_protected`（用于测试或额外保护），不能删除默认项。所有清理相关路径必须经过 `PathGuard`。

### 后续影响

- 测试通过追加临时保护路径模拟真实布局，不削弱默认保护。
- 任何新保护需求直接改代码并加测试，不走配置。

## ADR-005：当前阶段不实现执行器

日期：2026-12-01
状态：Accepted

### 背景

开发指令明确：执行器需先提交威胁模型、设计、测试计划、隔离/恢复方案，并经用户明确批准。

### 决定

v0.1.0 不包含任何删除、移动、改名、修改文件的函数或命令；`preview` 只生成计划。

### 后续影响

- 未来执行器只能接受已保存、经人工审批的 Plan ID；执行前重新校验路径、inode/dev/size/mtime、规则版本、保护路径。
- 严禁 Shell 字符串拼接或 `rm -rf` 式执行。

## ADR-006：按 Stage 0 实测结果收紧保护路径

日期：2026-12-01
状态：Accepted

### 背景

Stage 0 审计发现测试服务器存在 4G swap、3.7G 宝塔回收站、673M HIDS 日志、513M 旧面板 venv、1.8G `/www/server` 运行环境、1.1G journal、422M atop、206M APT 缓存等对象。原有保护只覆盖 wpcache/wwwroot/数据库/HIDS/备份/证书/SSH/系统目录，未覆盖这些实测对象。

### 决定

在 `src/disksentry/paths.py` 默认策略中新增：

- `swap`：`/www/swap`、`/swap.img`、`/swapfile`
- `recycle_bin`：`/.Recycle_bin`、`/www/.Recycle_bin`
- `server_runtime`：收紧为 `/www/server` 整树（含面板、pyenv、pyporject_evn、plugin、panel/logs）
- `journald`：`/var/log/journal`，只能 `journalctl --vacuum-size`
- `atop`：`/var/log/atop`，由 atop 自身轮转
- `package_cache`：`/var/cache/apt`，只能 `apt clean`
- `system_backups`：`/var/backups`

同时保留只读统计能力；清理候选、规则根、预览计划全部拒绝这些路径。

### 原因

- 这些对象要么是恢复/回滚依赖（回收站、备份、旧 venv/旧数据），要么必须由原生机制维护（journald、atop、APT），要么是系统运行必需（swap、`/www/server`）。
- 实测证明它们会占据 GB 级空间，容易被“按大小/年龄”误伤。

### 被否决方案

- 只靠规则配置排除：配置可改，不能作为硬边界。
- 把 `/www/server` 仅按子目录保护：实测存在旧 venv、pyporject_evn、panel/logs 等未覆盖子目录。

### 后续影响

- 规则不能再以 `/www/server` 或其子目录为根；面板日志/旧 venv 需通过宝塔面板或人工处理。
- 未来若确实需要自动清理其中某类对象，必须单独评审并改为明确的、经过验证的维护机制。

## ADR-007：Django 5.2 管理后台 + Django Ninja + SQLite MVP

日期：2026-12-01
状态：Accepted

### 背景

用户需要后台管理：多服务器、扫描频率、阈值、处理策略、通知、AI Key 设置，以及给 AI 使用的接口。原项目只提供 CLI/stdio MCP。

### 决定

- Web 框架：Django 5.2 LTS。
- 管理界面：Django Admin（服务器/计划/阈值/策略/AI/通知 CRUD）+ Django Templates 自定义仪表盘。
- API：Django Ninja（不在同一项目混用 DRF）。
- 数据库：SQLite（单用户、低并发 MVP）；生产多人场景再评估 PostgreSQL。
- 调度：`manage.py run_due_scans` + launchd/cron/宝塔任务；不引入 Redis/RQ/Celery。
- AI：Anthropic / OpenAI 兼容，Key 只从环境变量读取；不存数据库。
- MCP：后台提供只读 stdio MCP（Django ORM），与 CLI 的 MCP 分离。
- 执行器：不实现；`auto_plan` 也只做提醒/分析，不删除。

### 原因

- 符合 `Standards/Python/django-ai-development-standard.md` 的默认选型与安全约束。
- 依赖少、可维护、适合个人/内部工具；不引入新的常驻服务。
- SQLite 让 MVP 可以直接运行；后续迁移有明确路径。

### 被否决方案

- DRF：用户明确提到 Ninja；Ninja 类型注解更适合轻量 API，且不混用两套 API 框架。
- React/Vue 后台：内部工具，Django Templates + Admin 足够。
- Celery/Redis：当前没有必须的异步/分布式任务；管理命令 + 系统调度更轻。
- 把 AI Key 存数据库：违反凭据最小暴露原则；环境变量更安全。

### 后续影响

- 远程扫描需要目标服务器放置项目；后续可做 agent 部署/升级。
- 多人/公网部署前需迁移 PostgreSQL、启用 HTTPS/Secure Cookie、评估 django-axes 等。
- 真正的自动清理仍需执行器安全设计与用户批准。

## ADR-008：Django Admin 使用 django-unfold 美化

日期：2026-12-02
状态：Accepted

### 背景

内置 Django Admin 功能完整但视觉陈旧；用户明确要求使用 `django-unfold` 美化后台。项目已有 Django 5.2 + Python 3.13，符合 Unfold 0.111 的版本要求。

### 决定

- 安装 `django-unfold>=0.111,<0.112`。
- `INSTALLED_APPS` 中 `unfold` 及其 contrib 模块排在 `django.contrib.admin` 之前。
- Admin 类改用 `unfold.admin.ModelAdmin` / `StackedInline`。
- 配置 `UNFOLD`：站点标题、侧边栏导航、环境标识、Admin 首页统计卡片。
- 自定义 `core/templates/admin/index.html`，在默认 Unfold 仪表盘上方显示服务器数、未确认告警、监控入口和自动清理状态。

### 原因

- Unfold 是 Django Admin 主题/增强应用，不改变 Admin 的权限模型；比自建 React/Vue 后台轻。
- 与现有 Django 模板、Django Ninja、SQLite 兼容；不引入新的外部服务。
- 保留 Django Admin 的 CRUD、权限、CSRF 能力。

### 被否决方案

- 自建前端后台：成本高，超出内部工具范围。
- 其他 Admin 主题：用户指定 Unfold，且生态目录推荐。

### 后续影响

- 模板查找需要把 `core/templates` 放入 `TEMPLATES.DIRS`，以便覆盖 `admin/index.html`。
- Unfold 静态资源在 runserver 下由 staticfiles 提供；生产需 `collectstatic`。
- 窄视口下侧边栏默认折叠，这是 Unfold 的正常响应式行为。

## ADR-009：`auto_plan` 在后台生成并保存 Dry-run 计划

日期：2026-12-02
状态：Accepted

### 背景

后台已有处理策略 `auto_plan`，但之前只是字段占位；CLI 已有 `candidates` / `preview`，需要把两者连接起来，同时保持“没有执行器”的安全边界。

### 决定

- 新增 `CleanupPlan` 模型，保存计划 JSON、规则版本、候选文件、分类合计、风险与人工校验项。
- 本机服务器直接调用 `disksentry.preview.build_plan`；远程服务器通过 SSH 执行 `disksentry preview --json`，再回存后台。
- `run_scan` 在 `HandlingPolicy.mode == auto_plan` 时，扫描成功后按 `config/rules.toml` 中**已启用**的规则自动生成计划。
- 手动页面允许对任意规则（包括默认禁用的示例规则）生成计划；默认禁用规则不会参与自动计划。
- 计划状态只有 `pending_approval` / `empty` / `error`；没有执行动作。

### 原因

- 复用 CLI 已验证的候选/预览逻辑，避免后台重写一套文件遍历。
- 远程与本地行为一致；远程计划仍由目标服务器自己计算，减少传输与路径差异。
- 默认禁用规则 + 无执行器，保证自动计划不会变成自动删除。

### 被否决方案

- 在后台用快照 JSON 直接推导候选：快照只保存 Top 目录/大文件，信息不足且会漏文件。
- 后台直接删除/移动：超出当前安全边界。
- 自动启用示例规则：默认启用会在用户不知情时产生计划；保持显式启用。

### 后续影响

- 远程服务器必须同时部署 `config/rules.toml`。
- 自动计划会在每次扫描后执行一次候选遍历；规则根应尽量收敛，避免耗时。
- 执行器仍需单独设计与批准。
