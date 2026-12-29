# 部署说明（只读 agent）

> Agent 仍然只读：不安装 systemd 服务、不创建删除任务、不修改系统配置。中央后台部署见 `docs/PRODUCTION.md`。

## 1. 前置条件

- Ubuntu/Linux（macOS 可用于开发测试）。
- Python ≥ 3.11（Ubuntu 24.04 自带 3.12）。
- 运行用户：低权限账号，能读取目标目录元数据即可；**不要用 root**。
- 不需要 pip 安装任何运行时依赖；SQLite 由标准库提供。

## 2. 复制与验证

```bash
sudo mkdir -p /opt/disksentry
sudo cp -a /path/to/DiskSentry/. /opt/disksentry/
sudo chown -R <user>:<user> /opt/disksentry
cd /opt/disksentry
PYTHONPATH=src python3 -m disksentry --version
PYTHONPATH=src python3 -m disksentry --config config/rules.toml rules validate
```

### 2.1 只复制 agent（推荐）

后台只需要 agent 的 `src/`、`pyproject.toml` 和 `config/rules.toml`：

```bash
tar czf /tmp/disksentry-agent.tgz src pyproject.toml config
scp -P <ssh-port> /tmp/disksentry-agent.tgz <user>@<host>:/tmp/
ssh -p <ssh-port> <user>@<host> \
  'sudo mkdir -p /opt/disksentry && sudo tar xzf /tmp/disksentry-agent.tgz -C /opt/disksentry && sudo chown -R <user>:<user> /opt/disksentry'
ssh -p <ssh-port> <user>@<host> \
  'cd /opt/disksentry && PYTHONPATH=src python3 -m disksentry --config config/rules.toml rules validate'
```

后台 `Server` 记录的默认路径：

- `remote_project_path=/opt/disksentry`
- `remote_db_path=/opt/disksentry/data/agent.db`
- `remote_config_path=/opt/disksentry/config/rules.toml`（留空时后台使用此默认值）

远程命令由后台通过 SSH 执行，不使用 `shell=True`，所有参数经过校验与 `shlex.quote`。

### 2.2 批量部署已登记的服务器

后台登记好服务器后，可在本机运行：

```bash
./scripts/deploy-agents.sh
```

脚本会：

1. 按服务器读取 `config/servers/<host>.toml`（不存在时回退 `config/rules.toml`），打包 `src/disksentry`、`pyproject.toml` 与该服务器规则配置（作为远端 `config/rules.toml`）；
2. 从 Django 后台读取所有启用且非本机的服务器（按记录顺序）；
3. 使用各服务器的 `ssh_port` / `ssh_user` / `ssh_key_path` 将 agent 解压到 `/opt/disksentry`；
4. 用各服务器的 `remote_python` 执行 `rules validate`；
5. 把部署成功服务器的 `ScanSchedule.next_run_at` 重置为当前时间，等待调度器扫描。

### 2.3 只下发分服务器规则

只更新各服务器 `/opt/disksentry/config/rules.toml`、不重传代码时运行：

```bash
./scripts/deploy-rules.sh
```

脚本从后台读取启用且非本机的服务器，使用 `config/servers/<host>.toml` 逐个通过 SSH 写入并执行 `rules validate`。分服务器规则文件位于 `config/servers/`，按各服务器实际存在的日志目录配置：`/www/wwwlogs`（站点访问/错误日志、宝塔免费 WAF 日志与站点历史日志备份，每组保留最新 5 个、30 天以上）、`/var/log/apt`、`/var/log/unattended-upgrades`、`/var/log/letsencrypt`、`/var/log/oneav`（已卸载残留或活跃代理轮转日志分开处理）、`/var/log/sssd`。所有规则只生成 Dry-run 候选。已对全部 8 台服务器完成下发并验证生成计划 #8–#15。

注意：宝塔服务器的默认 `python3` 可能是 3.6.8（低于 agent 要求的 3.11），需要把 `Server.remote_python` 设为 `/www/server/panel/pyenv/bin/python3`（Python 3.13）或系统中其他 ≥3.11 的解释器。

该脚本执行远程写操作；在 Claude Code 的自动权限模式下可能被安全策略拦截，需要用户在终端手动执行或显式授权。

## 3. 首次只读扫描

```bash
export DISKSENTRY_DB=/home/<user>/.local/share/disksentry/disksentry.db
PYTHONPATH=src python3 -m disksentry scan \
  --root / --depth 2 --max-entries 200000 --time-budget 120 \
  --markdown-out /home/<user>/disksentry-report.md
```

建议先小范围试跑（例如 `--root /var/log`），确认耗时与权限后再全盘。

## 4. 查看与异常

```bash
PYTHONPATH=src python3 -m disksentry top --limit 20
PYTHONPATH=src python3 -m disksentry anomaly --config config/rules.toml
PYTHONPATH=src python3 -m disksentry report --format markdown --out /home/<user>/report.md
```

## 5. MCP

按 `docs/MCP-CLIENT.md` 配置 Claude Desktop。不要开放端口；用 SSH stdio。

## 5.1 日志轮转（测试服务器已验证）

Ubuntu 的 `/var/log` 常见权限是 `drwxrwxr-x root syslog`。如果 logrotate 配置缺少 `su root syslog`，会报 `parent directory has insecure permissions` 并跳过整个目录。测试服务器已按 `docs/LOGROTATE.md` 修复：

- `/etc/logrotate.d/rsyslog` 增加 `su root syslog`
- 新增 `config/logrotate/zz-disksentry-messages` 与 `zz-disksentry-applogs`

部署到其他服务器前，先 `logrotate -d` 检查是否出现 `insecure permissions`；不要直接 `chmod 755 /var/log`。

## 5.2 Journald

默认 journald 没有显式容量上限，可能增长到 GB 级。清理使用原生命令：

```bash
journalctl --disk-usage
journalctl --vacuum-size=200M
```

测试服务器已执行一次（1.1G → 149.6M）。如需长期上限，单独批准 `/etc/systemd/journald.conf.d/99-disksentry.conf` 的 `SystemMaxUse` / `MaxRetentionSec` 并重启 journald。详见 `docs/JOURNALD.md`。

## 5.3 HIDS（宝塔 bt_hids）

HIDS 核心数据不能直接删除。官方入口是插件 `set_log`（`logConf.json` + `_cleanup_expired_files` + SIGUSR1）。测试服务器已设置 `log_size=100MB`、`log_retention=5`、`log_max_per_day=3`，HIDS 675M → 500M；`high_log.json` 约 400M，插件在 500MB 时自截断。详见 `docs/HIDS.md`。

## 5.4 Atop

atop 由 `atop-rotate.timer` 每天 00:00 重启并按 `/etc/default/atop` 的 `LOGGENERATIONS` 删除旧文件。测试服务器已把保留期从 28 天调为 14 天，并删除 226M 的 `atop_20261101`；422M → 207M，未重启 atop。详见 `docs/ATOP.md`。

## 5.5 后台远程扫描与 Dry-run 计划

1. 在后台登记服务器：`is_local` 不勾选，填写 host/port/user/key/project/db/config。
2. 在 `ScanSchedule` 设置扫描根、深度、时间预算和间隔。
3. 点“立即只读扫描”，后台通过 SSH 执行 agent 的 `scan --json`。
4. 处理策略选择“自动生成 Dry-run 计划”时，扫描完成后会按 `config/rules.toml` 中**已启用**的规则生成计划。
5. 也可以打开“清理规则”页，对任意规则（包括默认禁用的示例规则）手动生成计划。
6. 计划只保存候选、规则版本和人工校验项，不包含执行函数。

## 6. 升级与卸载

- 升级：替换 `/opt/disksentry` 代码；SQLite 文件保留，schema 兼容（`PRAGMA user_version`）。
- 卸载：删除 `/opt/disksentry` 与 `~/.local/share/disksentry/` 即可；没有系统服务、定时器或计划任务。

## 7. 当前边界

- Agent 不安装 systemd 服务/timer。
- Agent 不创建宝塔计划任务。
- Agent 不修改 logrotate/journald/systemd-tmpfiles。
- Agent 不执行删除、移动、改名。
- 中央后台可以定时触发只读扫描，并生成 Dry-run 清理计划；仍没有删除执行器。
- 后台生产部署（PostgreSQL/Gunicorn/Nginx/HTTPS/备份）见 `docs/PRODUCTION.md`。

## 8. 资源检查

```bash
# 扫描耗时
time PYTHONPATH=src python3 -m disksentry scan --root /var/log --depth 3

# SQLite 大小与行数
ls -lh "$DISKSENTRY_DB"
sqlite3 "$DISKSENTRY_DB" "SELECT (SELECT COUNT(*) FROM scan_runs) AS runs, (SELECT COUNT(*) FROM dir_summary) AS dirs, (SELECT COUNT(*) FROM large_files) AS large;"
```

如果 SQLite 增长过快，先降低 `--summary-depth`、`--max-dir-rows` 或提高 `--summary-min-size`；历史保留策略需单独设计。
