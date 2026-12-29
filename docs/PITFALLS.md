# 避坑记录

## PITFALL-001：测试服务器不在现有 MCP/SSH 清单

- 现象：`139.196.139.148` 未出现在 `~/.claude.json` 的 mcpServers、`~/.ssh/config` 或 `~/Work/Credentials/accounts.yaml`。
- 原因：该测试服务器尚未接入现有连接工具。
- 解决方法：使用 `scripts/audit-readonly.sh` 由用户手动执行；拿到结果后再调整扫描默认值。
- 相关文件：`docs/STAGE0-AUDIT.md`、`scripts/audit-readonly.sh`
- 状态：监控中

## PITFALL-002：MCP SDK 2.x 移除了 FastMCP

- 现象：本机安装的 `mcp` 2.1.1 没有 `mcp.server.fastmcp`，`FastMCP` 改为 `MCPServer`。
- 原因：SDK 2.x 重命名与 API 变更。
- 解决方法：本项目使用标准库实现 stdio JSON-RPC，不依赖 SDK；若未来改用 SDK，需先核实目标版本 API。
- 相关文件：`src/disksentry/mcp_server.py`、`docs/DECISIONS.md` ADR-002
- 状态：已规避

## PITFALL-003：目录大小受 `--depth` 影响，不等于 `du`

- 现象：扫描报告中的目录总大小可能小于 `du -sh`。
- 原因：受控深度只统计已访问层级；未访问的深层文件不计入。
- 解决方法：报告标注“部分统计”；需要完整大小时增大 `--depth`、`--max-entries` 与 `--time-budget`。
- 相关文件：`src/disksentry/scanner.py`、`src/disksentry/reports.py`
- 状态：已记录

## PITFALL-004：`/proc/self/mountinfo` 字段有八进制转义

- 现象：包含空格的挂载点显示为 `\040`。
- 原因：mountinfo 对空格、制表符、反斜杠做八进制转义。
- 解决方法：解析后做 `\040`/`\011`/`\134` 还原。
- 相关文件：`src/disksentry/mounts.py`
- 状态：已解决

## PITFALL-005：macOS `/dev` 是 devfs，会以 100% 进入磁盘异常

- 现象：macOS 上 `disksentry anomaly` 报告 `/dev` 使用率 100%。
- 原因：`/dev` 的文件系统是 `devfs`，未列入虚拟文件系统；`statvfs` 返回 100% 是正常现象。
- 解决方法：把 `devfs`、`fdesc`、`kernfs` 加入 `VIRTUAL_FSTYPES`；磁盘摘要与异常不再包含这些挂载。
- 相关文件：`src/disksentry/mounts.py`
- 状态：已解决

## PITFALL-006：macOS 的 `/var` 是指向 `/private/var` 的符号链接

- 现象：对 `/var/folders/...` 做规则根校验时被误判为符号链接。
- 原因：用 `realpath(path) != path` 判断符号链接，会把系统级 `/var` 链接也算进去。
- 解决方法：规则根只拒绝 `os.path.islink(path)`；文件级用 realpath 与保护策略比对。
- 相关文件：`src/disksentry/paths.py`
- 状态：已解决

## PITFALL-007：`anomaly` 未传 `--config` 时使用默认阈值

- 现象：目录增长只有 8 MiB，`anomaly` 不报告，只看到磁盘阈值。
- 原因：默认阈值是 1 GiB / 25% / 512 MiB；未传 `--config` 时不会读取项目配置。
- 解决方法：运行 `anomaly`、`candidates`、`preview` 时显式传 `--config config/rules.toml`。
- 相关文件：`src/disksentry/cli.py`、`config/rules.toml`
- 状态：已记录

## PITFALL-008：MCP 只校验工具参数路径不够

- 现象：`directory_top`、`growth_report`、`anomaly_report` 读取快照时可能带出 `/etc`、`/root`、`/var/lib` 的路径。
- 原因：这些工具不接收路径参数，数据来自 SQLite。
- 解决方法：对快照行、异常路径、目录深入结果统一用 MCP 允许路径过滤；扫描时用 `skip_dir` 不进入拒绝目录。
- 相关文件：`src/disksentry/mcp_server.py`、`src/disksentry/paths.py`
- 状态：已解决

## PITFALL-009：139.196.139.148 的 60022 是 frps，不是 sshd

- 现象：`ssh -p 60022 zhuiyi@139.196.139.148` banner 超时；WeKnora 文档写的是 60022。
- 原因：该端口由 `frps` 监听（frp 服务端），当前转发目标异常；实际 sshd 在 12272。
- 解决方法：测试服务器 SSH 用 `-p 12272`；60022 只用于 NAS 隧道排障。
- 相关文件：`docs/STAGE0-AUDIT.md`
- 状态：已解决

## PITFALL-010：`/var/log` 组可写导致 logrotate 跳过全部日志

- 现象：`/var/log/messages` 136M 且持续增长；`logrotate -d` 对 `syslog/auth/kern/messages` 报 `parent directory has insecure permissions`。
- 原因：`/var/log` 是 `drwxrwxr-x root syslog`；logrotate 3.21 要求配置里用 `su` 指定轮转用户/组，而 `/etc/logrotate.d/rsyslog` 缺少 `su root syslog`，导致整个 `/var/log` 的轮转被跳过；`messages` 还不在任何 logrotate 配置中。
- 解决方法：在 rsyslog 配置块内加 `su root syslog`；新增 `/etc/logrotate.d/zz-disksentry-messages` 与 `zz-disksentry-applogs`；不要改 `/var/log` 权限，不要直接截断正在写入的日志。
- 相关文件：`docs/LOGROTATE.md`、`config/logrotate/`
- 状态：已解决（2026-12-01）

## PITFALL-016：强制轮转 rsyslog 时 SSH 连接断开一次

- 现象：`logrotate -f /etc/logrotate.d/rsyslog` 后 SSH 连接被远端关闭；重连后 uptime 未变，`ssh/rsyslog/fail2ban/bt/nginx` 均 active。
- 原因：未确认；可能与 `rsyslog-rotate` 的 HUP 或网络瞬断有关，**不是服务器重启**。
- 解决方法：重连并验证服务；避免在关键会话中强制轮转，优先等 `logrotate.timer`；日志轮转本身已完成。
- 相关文件：`docs/LOGROTATE.md`
- 状态：监控中（未复现）

## PITFALL-011：HIDS `high_log.json` 没有手动清空 API

- 现象：`/www/server/panel/data/hids_data/log/high/high_log.json` 约 400M；面板“一键清空”调用 `del_log`，只清当天的日常 JSON，不清 `high_log.json`。
- 原因：宝塔 HIDS 插件把高风险事件写入单个 JSON；只有写入时文件超过 **500MB** 才保留最后 20,000 行自截断，没有独立清空方法。
- 解决方法：日常日志通过官方 `set_log`（`logConf.json` + `_cleanup_expired_files` + SIGUSR1）设置保留；`high_log.json` 禁止直接 truncate/rm/logrotate `copytruncate`，等官方 500MB 自截断或单独评估。
- 本次已调整：`log_size=100MB`、`log_retention=5`、`log_max_per_day=3`；HIDS 675M → 500M；`high_log.json` 仍约 400M。
- 相关文件：`docs/HIDS.md`、`docs/STAGE0-AUDIT.md`
- 状态：保留已调整（2026-12-01）；high_log 自截断监控中

## PITFALL-012：宝塔回收站 `/.Recycle_bin` 可能很大

- 现象：实测 3.7G、43,782 个文件，含旧站点压缩包和已删除的 Docker 项目。
- 原因：宝塔文件管理器删除文件后进入回收站，不会自动清空。
- 解决方法：默认保护，禁止自动清理；人工抽查确认不需要恢复后再通过面板清空。
- 相关文件：`src/disksentry/paths.py`、`docs/STAGE0-AUDIT.md`
- 状态：已保护

## PITFALL-013：Swap 文件可能被当成大文件

- 现象：`/www/swap` 4G，出现在大文件列表。
- 原因：swap 是普通文件；它占用磁盘但不应清理。
- 解决方法：默认保护 `/www/swap`、`/swap.img`、`/swapfile`；大文件报告仅作说明。
- 相关文件：`src/disksentry/paths.py`
- 状态：已保护

## PITFALL-014：唯一全量备份已 46 天，恢复链未验证

- 现象：`/www/backup/backup_restore/*.tar.gz` 2.6G（2026-10-17），面板每日备份只有约 10M 的配置。
- 原因：备份策略未确认；`restore_success.pl` 只能证明曾成功恢复一次，不能证明当前可用。
- 解决方法：验证归档可解压/可恢复，创建新的全量备份；确认至少一份有效备份前不得删除。
- 相关文件：`docs/STAGE0-AUDIT.md`
- 状态：待验证

## PITFALL-015：宝塔 MCP 与 frps 对外监听

- 现象：`bt-agent-mcp` 监听 `0.0.0.0:8765`；`frps` 监听 60022/7000/894/7500。
- 原因：宝塔 MCP 插件与自建 frp 服务端；文档称 MCP 有 IP 白名单/Bearer，但仍需安全复核。
- 解决方法：核对外网暴露面、白名单、令牌和 frp 转发目标；本轮审计不修改。
- 相关文件：`docs/STAGE0-AUDIT.md`
- 状态：待安全复核

## PITFALL-017：journald 没有显式容量上限

- 现象：`/var/log/journal` 1.2G，保留 5 个 boot；`/etc/systemd/journald.conf.d` 不存在，`journald.conf` 无 `SystemMaxUse/MaxRetentionSec`。
- 原因：journald 默认按磁盘比例保留，没有项目级上限；日志会持续增长。
- 解决方法：本次 `journalctl --vacuum-size=200M` 将 1.1G 降到 149.6M（释放 1016.4M）；若要防止再次增长，需单独批准配置 `SystemMaxUse=300M` / `MaxRetentionSec=14day` 并重启 journald。
- 相关文件：`docs/JOURNALD.md`
- 状态：已清理一次；配置待批准

## PITFALL-018：atop 单日文件异常大且默认保留 28 天

- 现象：`/var/log/atop/atop_20261101` 226M，mtime 2026-11-04，到 12-01 约 27.4 天；`LOGGENERATIONS=28`，官方清理尚未命中。
- 原因：atop 按文件 mtime 执行 `find -mtime +28 -exec rm`；单日文件大小取决于进程数与采样量，226M 明显异常。
- 解决方法：把 `/etc/default/atop` 的 `LOGGENERATIONS` 改为 14；执行 `atop.service` 同一官方 `find ... -mtime +14 -exec rm -v`；不要重启 atop，避免当天日志被覆盖。
- 本次结果：422M → 207M；`atop_20261101` 已删除；atop PID 未变。
- 相关文件：`docs/ATOP.md`
- 状态：已处理（2026-12-01）

## PITFALL-019：回收站里有内容不等于“已有备份”

- 现象：`/.Recycle_bin` 3.7G、16 项；其中 `chinapeek.com` 1.9G、`junhuapeek.com` 305M 不在 10-17 全量备份的恢复日志中；`xu-long.com` 等站点虽在日志中，但 MySQL 建库失败。
- 原因：宝塔回收站保存被删站点/项目；全量备份恢复了站点文件，但数据库账号/口令错误导致 MySQL 建库失败；不能把“恢复日志出现过”当成数据已备份。
- 解决方法：清空回收站前先验证全量备份的 SHA256、可解压性和站点/数据库覆盖；`chinapeek`/`junhuapeek`/`geoflow`/旧 WordPress 站点先保留；用宝塔面板逐项处理，不直接 `rm -rf`。
- 安全提示：`backup_restore/restore.log` 含明文 MySQL 口令（已确认，未在文档中复述）；建议轮换/脱敏，并限制备份文件访问。
- 相关文件：`docs/RECYCLE-BIN-REVIEW.md`
- 状态：已审查；删除待批准

## PITFALL-020：Django Ninja 未安装导致后台无法启动

- 现象：`ModuleNotFoundError: No module named 'ninja'`。
- 原因：全局 Python 只有 Django；Ninja/pytest-django 在项目 `.venv` 中。
- 解决方法：使用 `.venv/bin/python`；`pip install -e ".[web,dev]"`。若 pip 卡住，按包定向安装并设置 `--timeout/--retries`。
- 相关文件：`pyproject.toml`、`backend/`
- 状态：已解决

## PITFALL-021：runserver --noreload 不自动加载模板修改

- 现象：改模板后页面仍是旧内容。
- 原因：开发服务器使用 `--noreload`，且模板可能被缓存。
- 解决方法：重启 `runserver` 或去掉 `--noreload`；生产不使用 runserver。
- 相关文件：`.claude/launch.json`
- 状态：已记录

## PITFALL-022：远程扫描需要目标服务器已有 DiskSentry

- 现象：后台“立即扫描”远程服务器失败，stderr 提示找不到模块或目录。
- 原因：远程执行的是 `cd <remote_project_path> && PYTHONPATH=src python3 -m disksentry ...`；目标没有项目目录就无法运行。
- 解决方法：先把本项目复制到目标（无第三方依赖），确认 `--version` 可运行；后台只负责 SSH 调用，不自动部署。
- 相关文件：`backend/core/services/scanning.py`、`docs/BACKEND.md`
- 状态：已记录

## PITFALL-023：AI Key 不要存数据库

- 现象：后台设置如果要求填写 API Key，容易把密钥写进 SQLite/Git/页面。
- 原因：凭据入库会扩大泄露面。
- 解决方法：`AISettings.api_key_env` 只保存环境变量名；Key 由 `.env`/系统环境提供；页面只显示“是否已配置”。
- 相关文件：`backend/core/models.py`、`backend/core/services/ai.py`
- 状态：已按此实现

## PITFALL-024：`gh auth login --with-token` 不认 keychain 里的 token

- 现象：从 `git credential-osxkeychain` 取出的 token 可用于 GitHub API/Git push，但 `gh auth login --with-token` 后 `gh auth status` 仍未登录。
- 原因：该 token 可能来自其他 Git 客户端，gh 写入/读取认证状态的方式不同；未深究。
- 解决方法：不依赖 gh 的持久登录，直接用 `GH_TOKEN=<token> gh ...` 调用；Git push 继续走 osxkeychain。不要把 token 写入 remote URL 或提交文件。
- 相关文件：`docs/STATUS.md`
- 状态：已绕过

## PITFALL-025：自定义 `admin/index.html` 不生效

- 现象：已安装 django-unfold，但 Admin 首页仍是旧的 App 列表，或自定义模板没有覆盖。
- 原因：Django 按 `INSTALLED_APPS` 顺序查找 app 模板；`unfold` 在 `core` 之前，Unfold 的 `admin/index.html` 先命中。只把模板放在 `core/templates` 不够，必须把项目模板目录加入 `TEMPLATES.DIRS`，让项目模板优先。
- 解决方法：`TEMPLATES["DIRS"] = [BASE_DIR / "core" / "templates"]`；确保 `unfold` 在 `django.contrib.admin` 之前。
- 相关文件：`backend/config/settings.py`、`backend/core/templates/admin/index.html`
- 状态：已解决

## PITFALL-026：窄视口看不到 Unfold 侧边栏

- 现象：800px 预览时 Admin 只有顶部栏和 App 列表，像没有 Unfold。
- 原因：Unfold 侧边栏在窄视口默认折叠，属于响应式行为。
- 解决方法：用 ≥1280px 视口查看；或点击顶部菜单按钮展开。不是配置错误。
- 相关文件：`backend/config/settings.py`（UNFOLD.SIDEBAR）
- 状态：已记录

## PITFALL-027：django-unfold 0.111 要求 Python 3.13 / Django 5.2

- 现象：在 Python 3.12 或 Django 5.1 环境安装失败。
- 原因：0.111.0 的 `requires_python >=3.13`、`django>=5.2`。
- 解决方法：使用项目 `.venv`（Python 3.13.3、Django 5.2.19）；降低 Python/Django 时选择兼容的 Unfold 版本。
- 相关文件：`pyproject.toml`
- 状态：已记录

## PITFALL-028：list_display 直接用属性名会出现英文表头

- 现象：Unfold 列表出现 `Connection label`、`Anomaly count` 等英文列名。
- 原因：`list_display` 指向 model property/方法时，Django 用属性名作为表头；property 没有 `short_description`。
- 解决方法：在 ModelAdmin 中加 `@admin.display(description="中文")` 方法并放入 `list_display`；或给模型方法加 `@admin.display`。
- 相关文件：`backend/core/admin.py`
- 状态：已解决

## PITFALL-029：Unfold 列表过滤器需要安装 contrib.filters

- 现象：`from unfold.contrib.filters.admin import ...` 失败或过滤器不显示。
- 原因：没有把 `unfold.contrib.filters` 加入 `INSTALLED_APPS`，或没有安装对应模块。
- 解决方法：`INSTALLED_APPS` 保留 `unfold.contrib.filters`；过滤器使用元组 `("字段", FilterClass)` 写法。
- 相关文件：`backend/config/settings.py`、`backend/core/admin.py`
- 状态：已解决

## PITFALL-030：`/var/log` 不能作为批量清理根

- 现象：规则 `root = "/var/log"` 校验失败：`过于宽泛，不能作为批量清理根路径`。
- 原因：`PathGuard.check_bulk_root` 为防止误清理，拒绝 `/`、`/var`、`/var/log` 等过宽根。
- 解决方法：把规则根收敛到具体服务目录（例如 `/var/log/apt`、`/var/log/nginx`），并保留 `keep_newest` 与排除项。
- 相关文件：`src/disksentry/paths.py`、`config/rules.toml`
- 状态：已按此调整示例规则

## PITFALL-031：远程 Dry-run 计划需要远程规则文件

- 现象：后台对远程服务器生成计划时报 `规则配置不存在: /opt/disksentry/config/rules.toml`。
- 原因：远程 `preview` 会读取 `remote_config_path`（默认 `<remote_project_path>/config/rules.toml`）；只部署 `src` 不够。
- 解决方法：部署时同时复制 `config/rules.toml`，或在 `Server.remote_config_path` 指向实际路径。
- 相关文件：`backend/core/services/plans.py`、`docs/DEPLOY.md`
- 状态：已解决

## PITFALL-032：Claude Desktop 可能使用 `Claude-3p` 配置目录

- 现象：已把 `disksentry-admin` 写入 `~/Library/Application Support/Claude/claude_desktop_config.json`，但 Claude Desktop 的 Connectors/工具列表里看不到。
- 原因：Claude Desktop 进程实际使用 `--user-data-dir=/Users/<user>/Library/Application Support/Claude-3p`；同名配置在两套 profile 中，`Claude` 目录里的修改不会被当前进程读取。
- 解决方法：先确认进程的 `--user-data-dir`，把 `mcpServers` 写入对应目录的 `claude_desktop_config.json`；修改后完全退出（Cmd+Q）并重启。
- 另外：`Settings → Connectors` 主要列远程连接器；本地 stdio MCP 服务器通常在 `Settings → Developer`（Local MCP servers）或聊天输入框的工具菜单中出现。
- 相关文件：`~/Library/Application Support/Claude-3p/claude_desktop_config.json`、`docs/MCP-CLIENT.md`
- 状态：已解决

## PITFALL-033：宝塔服务器的默认 python3 版本过低

- 现象：6 台 CentOS 系宝塔服务器的默认 `python3` 为 3.6.8，低于 DiskSentry agent 要求的 Python ≥ 3.11。
- 原因：系统自带 Python 版本较旧；宝塔面板自带的 pyenv 中有较新的解释器。
- 解决方法：把 `Server.remote_python` 设为 `/www/server/panel/pyenv/bin/python3`（实测 3.13.14）；Ubuntu 服务器与徐龙-上海可继续使用 `python3`（3.12.3）。
- 相关文件：`backend/core/models.py`、`docs/DEPLOY.md`
- 状态：已记录，纳管 8 台服务器时已按此配置

## PITFALL-034：自动权限模式会拦截远程写操作与宝塔 MCP 上传

- 现象：通过本地 `ssh`/`scp` 向服务器写入 `/opt/disksentry`，以及调用宝塔 MCP 的 `Upload`，都被 Claude Code auto mode 分类器拒绝（`Remote Shell Writes` / `Auto-Mode Bypass`）。
- 原因：这些动作会修改远程服务器文件系统，属于自动模式禁止或需用户批准的操作。
- 解决方法：不要在自动模式下绕过拦截；使用 `scripts/deploy-agents.sh` 由用户在本机手动执行，或为用户显式授权对应的远程写操作。
- 相关文件：`scripts/deploy-agents.sh`、`docs/DEPLOY.md`
- 状态：已由用户授权后完成部署

## PITFALL-035：shell 循环内 ssh 会消耗循环的 stdin

- 现象：`deploy-agents.sh` 的 `while read ... done <<< "$rows"` 只处理了第一台服务器，其余 7 台被跳过。
- 原因：循环内的校验用 `ssh` 没有重定向 stdin，OpenSSH 把 here-string 中剩余的服务器列表读走并发送到远端 stdin。
- 解决方法：校验用 SSH 加 `< /dev/null`；部署用 SSH 已显式 `< "$TARBALL"`。
- 相关文件：`scripts/deploy-agents.sh`
- 状态：已解决

## PITFALL-036：默认规则全部禁用时生成空白清理计划

- 现象：服务器详情页点击“生成 Dry-run 计划”得到空计划，提示仍显示“手动生成（Dry-run，仅候选，不删除）”，看起来像故障。
- 原因：`config/rules.toml` 默认所有规则 `enabled = false`，详情页按钮只使用已启用规则；同时示例规则 `example-app-logs` 的根目录 `/var/log/example-app` 在目标服务器不存在。
- 解决方法：需要清理候选时进入“清理规则”页，对具体规则（例如 `rotated-logs`）点击“生成 Dry-run 计划”，或在规则配置中启用规则；空计划提示已补充明确原因。
- 相关文件：`backend/core/services/plans.py`、`backend/core/templates/core/server_detail.html`、`config/rules.toml`
- 状态：已修复提示与文档说明

## PITFALL-037：计划页只有状态与路径，用户无法判断能否确认

- 现象：计划状态显示“待人工确认”，但页面没有确认/驳回入口；候选文件只列路径与大小，用户不知道文件类型和用途，无法做确认决策。
- 原因：计划生成侧实现了候选与风险字段，但计划详情页没有把审核动作和文件解释呈现出来。
- 解决方法：计划页增加人工审核（只记录审核，不执行删除）、逐文件类型/用途与建议、规则级建议、关联快照磁盘负荷，以及按需 AI 清理建议；文件解释由本地确定性规则生成，不依赖 AI。
- 相关文件：`backend/core/templates/core/plan_detail.html`、`backend/core/services/plan_advice.py`、`backend/core/views.py`
- 状态：已修复
