# 部署说明（只读阶段）

> 本阶段不安装系统服务、不创建计划任务、不修改宝塔/系统配置。以下步骤只复制代码并运行只读命令。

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

## 6. 升级与卸载

- 升级：替换 `/opt/disksentry` 代码；SQLite 文件保留，schema 兼容（`PRAGMA user_version`）。
- 卸载：删除 `/opt/disksentry` 与 `~/.local/share/disksentry/` 即可；没有系统服务、定时器或计划任务。

## 7. 本阶段明确不做

- 不安装 systemd 服务/timer。
- 不创建宝塔计划任务。
- 不修改 logrotate/journald/systemd-tmpfiles。
- 不执行删除、移动、改名。
- 不部署 Web 后台、Docker、Node。

## 8. 资源检查

```bash
# 扫描耗时
time PYTHONPATH=src python3 -m disksentry scan --root /var/log --depth 3

# SQLite 大小与行数
ls -lh "$DISKSENTRY_DB"
sqlite3 "$DISKSENTRY_DB" "SELECT (SELECT COUNT(*) FROM scan_runs) AS runs, (SELECT COUNT(*) FROM dir_summary) AS dirs, (SELECT COUNT(*) FROM large_files) AS large;"
```

如果 SQLite 增长过快，先降低 `--summary-depth`、`--max-dir-rows` 或提高 `--summary-min-size`；历史保留策略需单独设计。
