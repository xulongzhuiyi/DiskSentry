# Stage 0 只读审计报告

> 状态：**已完成（2026-12-01）**
> 服务器：`139.196.139.148`（宝塔 `:27068`，SSH `:12272`，hostname `iZuf64kquo56chfsdwt380Z`）
> 方式：SSH 只读命令；未删除、未移动、未安装、未重启、未改配置、未创建计划任务、未读取业务文件内容。
> **2026-12-01 更新**：经用户批准，已完成日志轮转修复、journald 清理、HIDS 保留策略调整与 atop 日志处理（见第 14 节、`docs/LOGROTATE.md`、`docs/JOURNALD.md`、`docs/HIDS.md`、`docs/ATOP.md`）；回收站只读审查完成（`docs/RECYCLE-BIN-REVIEW.md`），未删除；其余写操作仍未执行。
> 结论口径：**实测事实** / **推测** / **待验证** 分开标注。

## 0. 结论摘要

- **磁盘不紧张但增长源明确**：40G 总量，21G 已用，17G 可用，57%；inode 12%。没有立即写满风险。
- **最大静态占用**：`/www` 11G（其中 swap 4G、server 3.4G、backup 2.9G、wwwroot 545M）、`/.Recycle_bin` 3.7G、`/usr` 3.5G、`/var` 2.8G。
- **最需要处理的增长源**：HIDS `high_log.json` 约 400M（插件 500MB 自截断；保留策略已调为 5 天）；atop 已从 422M 降到 207M；`/var/log/messages` 136M 与 journald 1.1G 已处理（见第 14 节），面板 `task.log` 47M 已轮转。
- **可回收但必须人工确认**：回收站 3.7G、唯一全量备份 2.5G（2026-10-17）、旧面板 pyenv 513M、旧 MySQL 数据 215M、旧 PHP/Nginx 备份 110M。
- **必须使用原生机制**：journald → `journalctl --vacuum-size`；apt → `apt clean`；HIDS → 宝塔面板 HIDS 日志管理；atop → 自身轮转；备份 → 先验证恢复链。
- 本次审计后已在 DiskSentry 代码中新增保护：swap、回收站、`/www/server` 全树、journald、atop、APT 缓存、`/var/backups`。

## 1. 系统与容量（实测）

| 项目 | 值 |
| --- | --- |
| 发行版 | Ubuntu 24.04.4 LTS (noble) |
| 内核 | Linux 6.8.0-100-generic x86_64 |
| 运行时长 | 5 天 12 小时；load 0.00 |
| CPU/内存 | 1.6 GiB RAM（已用 549 MiB，可用约 1.0 GiB）；swap 4.0 GiB（`/www/swap`，已用 235 MiB） |
| 根文件系统 | `/dev/vda3` ext4，40G 总量，21G 已用，17G 可用，57%（2026-12-01 日志/HIDS 清理后：20G 已用 / 18G 可用 / 53%） |
| inode | 2,608,144 总量，288,649 已用，12% |
| 其他挂载 | `/boot/efi` vfat 197M；其余为 proc/sys/dev/tmpfs 等虚拟文件系统 |
| 文件总数 | 244,317（`find / -xdev -type f`） |

## 2. 目录占用（实测，`du -xhd1/2`）

| 路径 | 大小 | 说明 |
| --- | --- | --- |
| `/www` | 11G | 含 4G swap、3.4G server、2.9G backup、545M wwwroot |
| `/.Recycle_bin` | 3.7G | 宝塔文件管理器回收站，43,782 个文件 |
| `/usr` | 3.5G | 系统与软件包 |
| `/var` | 2.8G | log 1.8G、lib 694M、cache 243M |
| `/home` | 138M | 其中 `/home/wcbackup` 138M（受 `/home` 保护） |
| `/root` | 135M | 受保护 |
| `/boot` | 88M | 内核与引导 |
| `/etc` | 22M | 系统配置 |
| `/tmp` | 1.1M | 很小 |

### `/www` 明细

| 路径 | 大小 | 说明 |
| --- | --- | --- |
| `/www/swap` | 4.0G | swap 文件，2026-11-26 创建 |
| `/www/server` | 3.4G | 宝塔运行环境与面板 |
| `/www/server/pyporject_evn` | 1.6G | Python 项目运行环境 |
| `/www/server/panel` | 1.8G | 面板本体；其中 data 702M、旧 pyenv 备份 513M、当前 pyenv 297M、BTPanel 120M、logs 47M、plugin 36M |
| `/www/server/panel/data/hids_data` | 673M | HIDS 日志（审计时；调整后 500M，见第 6/14 节） |
| `/www/server/panel/pyenv_20260817_093958` | 513M | 旧面板 Python venv 备份（目录名 2026-08-17） |
| `/www/server/nginx` | 23M | nginx 1.26.3 |
| `/www/backup` | 2.9G | 备份（见第 5 节） |
| `/www/wwwroot` | 545M | 当前站点：python 291M、pixhelper-pwa 235M、tailwindcss 20M、fnos 等 |
| `/www/wwwlogs` | 22M | nginx/请求日志；最大单文件约 2.6M |
| `/www/backup/backup_restore` | 2.5G | 唯一全量备份 tar.gz（2026-10-17） |
| `/www/backup/oldData` | 215M | 旧 MySQL 数据文件（2026-11-26） |
| `/www/backup/panel` | 101M | 面板每日配置备份（2026-11-22 至 12-01） |

### `/var` 明细

| 路径 | 大小 | 说明 |
| --- | --- | --- |
| `/var/log` | 1.8G | 见第 4 节 |
| `/var/log/journal` | 1.2G（`journalctl` 报 1.1G） | systemd journal |
| `/var/log/atop` | 422M | atop 日志，11 个文件（审计时；处理后 207M） |
| `/var/log/messages` | 136M | 今天仍在写；**不在 logrotate 配置中** |
| `/var/log/syslog` | 18M + `.1` 32M | rsyslog，已轮转 |
| `/var/log/auth.log.1` | 20M | 已轮转 |
| `/var/log/fail2ban.log` | 12M | fail2ban，未见独立 logrotate |
| `/var/lib` | 694M | bt-ai-browser 416M、apt 209M、dpkg 36M |
| `/var/lib/bt-ai-browser` | 416M | 宝塔 AI 浏览器/Playwright（Chromium） |
| `/var/cache` | 243M | apt 206M、fwupd 16M、swcatalog 7.9M |
| `/var/backups` | 2.6M | 系统备份 |

> 2026-12-01 清理后：journal 1.2G → 150M；`messages` 136M → `messages.1.gz` 12M + 新文件 11K；`syslog/auth/kern` 已轮转。上表为审计时快照。

## 3. 大文件（>100M，实测）

| 大小 | 修改日期 | 路径 | 判断 |
| --- | --- | --- | --- |
| 4.0G | 2026-11-26 | `/www/swap` | swap，正常但需保护 |
| 2.6G | 2026-10-17 | `/www/backup/backup_restore/20261017-1202_1792209727_backup.tar.gz` | 唯一全量备份，46 天前；有效性未验证 |
| 2.0G | 2026-07-25 | `/.Recycle_bin/.../chinapeek.com_20260725_130504.tar.gz` | 回收站内旧站点压缩包 |
| 418M | 2026-12-01 | `/www/server/panel/data/hids_data/log/high/high_log.json` | HIDS 高风险日志（审计时；现约 400M） |
| 319M | 2026-07-25 | `/.Recycle_bin/.../junhuapeek.com_20260725_221140.tar.gz` | 回收站旧压缩包 |
| 226M | 2026-11-04 | `/var/log/atop/atop_20261101` | atop 单日异常大文件（已按 14 天保留删除） |
| 189M | 2026-05-29 | `/var/lib/bt-ai-browser/.../chrome-headless-shell` | 宝塔 AI 浏览器运行时 |
| 157M | 2026-11-26 | `/www/server/panel/data/hids_data/log/2026-11-26.json` | HIDS 单日日志 |

> 2026-12-01 HIDS 保留调整后：11-25 26M / 11-26 150M 日常日志已按 5 天策略删除；`high_log.json` 仍约 400M，插件 500MB 自截断。
| 143M | 2026-04-22 | `/usr/lib/x86_64-linux-gnu/libLLVM.so.20.1` | 系统库 |
| 142M | 2026-12-01 | `/var/log/messages` | 未轮转系统日志 |
| 123M | 2026-11-26 | `/var/lib/bt-ai-browser/venv/.../playwright/driver/node` | 宝塔 AI 浏览器运行时 |

## 4. 日志与轮转（实测 + 推断）

- **journald**：`journalctl --disk-usage` 报 1.1G；`/etc/systemd/journald.conf.d` 不存在，`journald.conf` 未发现显式 `SystemMaxUse/MaxRetentionSec`。推断使用默认上限（约磁盘 10%），当前 1.1G，仍可增长。
- **2026-12-01 已清理**：`journalctl --vacuum-size=200M` 释放 **1016.4M**，journal 降至 **149.6M**，保留 boot `-1`（2026-11-26 05:38–10:20）与 `0`（2026-11-26 10:33–现在）；journald active，未重启。详见 `docs/JOURNALD.md`。未修改 journald 配置，后续仍会增长。
- **`/var/log/messages` 136M**：`/etc/logrotate.d/rsyslog` 只轮转 `syslog/mail.log/kern.log/auth.log/user.log/cron.log`，**没有 `messages`**。`logrotate -d` 也未显示 `considering log /var/log/messages`。这是最明确的日志轮转缺口。
- **2026-12-01 已修复**：`/var/log` 是 `drwxrwxr-x root syslog`，原 rsyslog 配置缺少 `su root syslog`，导致 `syslog/auth/kern` 等**全部** `/var/log` 轮转被 logrotate 跳过；已补 `su` 并新增 messages/applogs 配置。`messages` 136M → `messages.1.gz` 12M；`task.log` 47M → 1.9M gz；`fail2ban.log` 12M → 899K gz。详见 `docs/LOGROTATE.md`。
- **`/var/log/atop` 422M**：由 `atop-rotate.timer` 每日轮转；审计时保留 11 天。`atop_20261101` 单日 226M，明显异常。**2026-12-01 已处理**：`LOGGENERATIONS` 28 → 14，执行 `atop.service` 同一官方 `find ... -mtime +14 -exec rm`，删除 `atop_20261101`，422M → 207M；未重启 atop。详见 `docs/ATOP.md`。
- **`/www/server/panel/logs/task.log` 47M**：面板任务日志，未见 logrotate；今天仍在写。
- **`/var/log/fail2ban.log` 12M**：未见独立 logrotate。
- **`/var/log/syslog` / `auth.log`**：rsyslog 配置 `weekly rotate 4 compress`，正常。
- **`/var/log/btmp.1` 13M**：`btmp` 每月保留 1 份；失败登录记录，安全噪音但不大。

## 5. 备份与恢复链（实测 + 待验证）

| 路径/文件 | 大小/日期 | 判断 |
| --- | --- | --- |
| `/www/backup/backup_restore/*.tar.gz` | 2.6G / 2026-10-17 | 唯一全量备份；同目录有 `restore_success.pl`（10 字节）和 `restore.log`（10K，2026-10-17 16:02），**推测**曾成功恢复一次 |
| `/www/backup/panel/*.zip` | 10 个，约 10M/个，2026-11-22 至 12-01 | 面板配置每日备份，最近且有连续性 |
| `/www/backup/oldData/*` | 215M / 2026-11-26 | 旧 MySQL 数据文件；当前无 MySQL 服务 |
| `/www/backup/database/*.sql.zip/gz` | 3.5M / 2026-07-16、07-25 | 旧数据库导出，已过期 |
| `/www/backup/php83.Bak`、`php-fpm83.Bak` | 48M + 48M / 2026-07-11 | 旧 PHP 运行环境备份；当前无 PHP 服务 |
| `/www/backup/nginxBak` | 14M / 2025-06-07 | 旧 nginx 备份 |
| `/www/backup/file_history` | 460K | 文件变更历史 |

**待验证**：全量 tar.gz 是否可解压、是否包含当前站点与数据库、恢复链是否完整、是否有更新的全量备份。**不能仅凭日期删除**；在确认至少一份有效可恢复备份前，不得清理。

## 6. HIDS / 安全组件（实测）

- **产品**：宝塔 HIDS（`bt_hids` 插件，服务 `btpanelhids.service`，进程 `load_hids.py`）。
- **数据**：`/www/server/panel/data/hids_data` 673M（审计时；调整后 500M）。
  - `log/high/high_log.json` 418M，今天 22:40 仍在写（审计时；现约 400M）；
  - 每日 JSON：11-25 26M、11-26 156M、11-27 23M、11-28 25M、11-29 17M、11-30 18M、12-01 19M。
- **结论**：HIDS 核心数据，禁止直接删除；官方维护方式是插件 `set_log`（`logConf.json` + `_cleanup_expired_files` + SIGUSR1）。
- **2026-12-01 已调整保留**：`log_size=100MB`、`log_retention=5` 天、`log_max_per_day=3`；HIDS 数据 675M → **500M**；11-25/11-26 日常日志（约 176M）已由插件按 5 天窗口删除；`high_log.json` 仍约 400M，插件在 500MB 时保留最后 20,000 行自截断；PID 919 未变（SIGUSR1 热加载）。详见 `docs/HIDS.md`。
- **其他安全组件**：`BT-FirewallServices`、`fail2ban`、`bt-agent-mcp`（8765）、`history_check`（`/usr/local/bin/history_check agent`，静态 ELF 11MB，2026-11-26 起运行）。`history_check` 来源/用途待确认。

## 7. 服务与端口（实测）

运行中的关键服务：`bt`、`btpanelhids`、`bt-agent-mcp`、`BT-FirewallServices`、`fail2ban`、`frps`、`history_check`、`site_total`、`atop`、`rsyslog`、`nginx`、`ssh`、`systemd-journald` 等 33 个。

| 端口 | 进程 | 说明 |
| --- | --- | --- |
| 80 / 443 / 888 | nginx | 站点与面板反代 |
| 27068 | BT-Panel | 宝塔面板 |
| 8765 | python3（bt-agent-mcp） | 宝塔 MCP，监听 0.0.0.0 |
| 12272 | sshd | SSH |
| 60022 / 7000 / 894 | frps | frp 服务端；60022 对 NAS 的转发当前 SSH banner 超时 |
| 7500 | frps | frp 管理/监控端口，仅 127.0.0.1 |

**当前未运行**：MySQL/MariaDB、Redis、PHP、Docker（未安装）。当前站点以 Python/静态为主；回收站里的 WordPress/MySQL 内容是历史遗留。

## 8. 回收站与旧数据（人工确认项）

- `/.Recycle_bin` 3.7G，43,782 个文件，16 个顶层条目，时间 2026-05-26 至 2026-10-17；包含旧站点（chinapeek.com、junhuapeek.com、test.xu-long.com、xu-long.com、geoseosem.cn、wmgeo.cn、wmwangzhan.cn、agentgeo.cn、update.xu-long.com）和一个已删除的 Docker 项目 `geoflow`（约 290M）。
- **2026-12-01 只读审查完成**：逐项大小/文件数/日期已盘点；`chinapeek.com`（1.9G）与 `junhuapeek.com`（305M）不在 10-17 全量备份的恢复日志中；`xu-long.com` 等站点虽在恢复日志，但 MySQL 建库失败；`geoflow` 含代码、`.git`、Postgres 数据。**不建议整体清空**；建议先验证备份，再用宝塔面板逐项处理。详见 `docs/RECYCLE-BIN-REVIEW.md`。
- **安全发现**：`restore.log` 含明文 MySQL 口令（报告不复述）；建议确认是否复用并轮换/脱敏。
- `/www/server/panel/pyenv_20260817_093958` 513M：旧面板 venv 备份；当前面板使用 `/www/server/panel/pyenv`（297M）。
- `/www/backup/oldData` 215M：旧 MySQL 数据；当前无 MySQL 服务。
- `/www/backup/database` 3.5M：2026-07 的旧数据库导出。
- 以上均**未删除**；需要用户确认是否仍需要恢复/留档。

## 9. 调度现状（实测）

- **宝塔 cron**：仅 1 条，19:02 每日执行 ACME 证书续签（`/www/server/cron/3ab48...`）。日志显示证书续签找不到指定证书。
- **systemd timer**：`logrotate`、`atop-rotate`、`sysstat-collect/summary`、`certbot`、`fstrim`、`e2scrub_all` 等。
- **面板备份**：`/www/backup/panel` 每日 zip 由面板内部任务产生（推测；系统 cron 中未找到对应条目）。
- **尚未配置**：DiskSentry 扫描任务。后续应优先宝塔计划任务，不与 systemd timer 重复。

## 10. 风险、异常与待验证

| 项 | 级别 | 说明 | 状态 |
| --- | --- | --- | --- |
| `/var/log/messages` 未轮转 | 高 | 136M，持续增长；logrotate 配置缺少该路径 | **已处理 2026-12-01** |
| `/var/log` 轮转全部被跳过 | 高 | 目录 `0775 root:syslog`，rsyslog 配置缺 `su` | **已修复 2026-12-01** |
| HIDS `high_log.json` 约 400M | 中 | 插件 500MB 自截断；保留策略已调为 5 天 | **已调整 2026-12-01** |
| journald 1.1G | 中 | 无显式上限；可用 `journalctl --vacuum-size` | **已清理 2026-12-01（→149.6M）** |
| `/var/log/atop` 422M | 中 | 11-01 单日 226M 异常；自身轮转 | **已处理 2026-12-01（→207M）** |
| 回收站 3.7G | 中 | 16 项；chinapeek/junhuapeek 不在恢复日志；MySQL 建库失败 | **已审查 2026-12-01；未删除** |
| 面板 `task.log` / `fail2ban.log` | 中 | 47M / 12M，未轮转 | **已处理 2026-12-01** |
| 唯一全量备份 46 天 | 高 | 有效性/恢复链未验证；无更新全量备份 | 待验证 |
| 旧面板 pyenv 513M | 中 | 旧 venv 备份；当前 pyenv 297M | 待确认可删 |
| 旧 MySQL 数据 215M | 中 | 当前无 MySQL；旧数据用途不明 | 待确认 |
| `bt-agent-mcp` 0.0.0.0:8765 | 中 | 宝塔 MCP 对外监听；有 IP 白名单/Bearer（据文档） | 安全复核 |
| `frps` 60022/7000/894/7500 | 中 | frp 服务端；60022 当前转发异常 | 安全复核 |
| `history_check` 静态 ELF | 中 | 来源/用途未知，root 运行 | 待确认 |
| `/www/backup/php83.Bak` 等 | 低 | 旧运行环境备份；当前无 PHP | 待确认 |

## 11. 建议的下一步（需用户逐项批准）

1. ~~日志轮转~~ **已完成 2026-12-01**：新增 `/etc/logrotate.d/zz-disksentry-messages`、`zz-disksentry-applogs`；在 `/etc/logrotate.d/rsyslog` 补 `su root syslog`；已完成 dry-run、强制轮转与验证。详见 `docs/LOGROTATE.md`。
2. ~~journald~~ **已完成 2026-12-01**：`journalctl --vacuum-size=200M` 释放 1016.4M，1.1G → 149.6M；journald active，未重启。详见 `docs/JOURNALD.md`。
3. ~~HIDS~~ **已完成 2026-12-01**：通过官方 `set_log` 设置 100MB / 5 天 / 每日 3 份；HIDS 675M → 500M；`high_log.json` 仍约 400M，500MB 自截断。详见 `docs/HIDS.md`。
4. ~~atop~~ **已完成 2026-12-01**：`LOGGENERATIONS` 28 → 14；用 `atop.service` 同一官方 `find` 删除 226M 的 `atop_20261101`；422M → 207M；未重启 atop。详见 `docs/ATOP.md`。
5. ~~回收站~~ **只读审查已完成 2026-12-01**：16 项、3.7G 已盘点；不建议整体清空，先验证备份再决定。详见 `docs/RECYCLE-BIN-REVIEW.md`。
6. **备份**：验证 `backup_restore` tar.gz 可解压/可恢复；考虑创建新的全量备份；不要删除唯一有效备份。
7. **旧数据**：确认 `pyenv_20260817_093958`、`oldData`、旧数据库导出是否可归档/删除。
8. **安全**：复核 `bt-agent-mcp` 8765、`frps` 暴露面与 `history_check` 来源。
9. **DiskSentry**：在获得批准后部署只读扫描，先小范围试跑，再全盘；定时任务优先宝塔计划任务。

## 12. 审计方法与限制

- 连接：`ssh -p 12272 -i ~/.ssh/id_ed25519 root@139.196.139.148`（使用现有密钥，未尝试密码、未绕过认证）。
- 命令：`df`、`findmnt`、`du`、`find -printf`、`ls`、`stat`、`systemctl list/show`、`ss`、`ps`、`journalctl --disk-usage`、`logrotate -d`、`crontab -l`（脱敏）、读取 `/etc/logrotate.d/rsyslog` 与宝塔 cron 脚本/日志（系统配置，未读业务文件内容）。
- **未执行**：任何写操作、安装、删除、移动、重启、配置变更、计划任务创建。
- **未读取**：业务文件内容、备份归档内容、密钥/凭据；仅读取系统配置与 cron 脚本以确认轮转/调度。
- **限制**：`du`/`find` 为元数据统计；未做备份恢复测试；未登录宝塔面板/HIDS UI；未做长期增长趋势采样；未验证 `.Recycle_bin` 内文件完整性。

## 13. 已同步到代码的保护（本次审计后）

`src/disksentry/paths.py` 新增/收紧：

- `/www/swap`、`/swap.img`、`/swapfile`：swap 禁止清理。
- `/.Recycle_bin`、`/www/.Recycle_bin`：回收站禁止自动清理。
- `/www/server`：宝塔运行环境与面板数据整树保护（含 `pyporject_evn`、`pyenv*`、`panel/logs`、`plugin` 等）。
- `/var/log/journal`：journald 日志只能通过 `journalctl --vacuum-size` 管理。
- `/var/log/atop`：atop 日志由自身轮转管理。
- `/var/cache/apt`：APT 缓存只能通过 `apt clean` 管理。
- `/var/backups`：系统备份禁止自动删除。

只读统计仍允许访问这些路径；清理候选、规则根、预览计划均会拒绝。

## 14. 已执行变更（经用户批准，2026-12-01）

### 14.1 日志轮转

- **原因**：`/var/log` 为 `drwxrwxr-x root syslog`；logrotate 3.21 要求配置 `su`，原 `/etc/logrotate.d/rsyslog` 缺少 `su root syslog`，导致 `/var/log` 下全部日志被跳过。
- **修改**：
  - 备份 `/etc/logrotate.d/rsyslog` → `/root/disksentry-logrotate-backup-20261201/rsyslog.orig`
  - 在 rsyslog 配置块内加入 `su root syslog`
  - 新增 `/etc/logrotate.d/zz-disksentry-messages`（项目副本 `config/logrotate/zz-disksentry-messages`）
  - 新增 `/etc/logrotate.d/zz-disksentry-applogs`（项目副本 `config/logrotate/zz-disksentry-applogs`）
- **验证**：
  - `logrotate -d /etc/logrotate.conf` 无 `error` / `insecure permissions`
  - `messages` 136M → `messages.1.gz` 12M；新 messages 11K 且 rsyslog 继续写入
  - `task.log` 47M → `task.log.1.gz` 1.9M；新文件 407B
  - `fail2ban.log` 12M → `fail2ban.log.1.gz` 899K；新文件 0（等待事件）
  - `syslog`/`auth.log`/`kern.log` 已轮转，新文件权限 `syslog:adm 640`
  - `rsyslog`、`fail2ban`、`bt`、`nginx` 均 active；uptime 未变（未重启）
  - 磁盘使用率 57% → 56%，可用 17G
  - 下一次 `logrotate.timer`：2026-12-02 00:00
- **回滚**：见 `docs/LOGROTATE.md` 第 4 节。
- **注意**：强制轮转 rsyslog 时 SSH 连接断开一次；重连后 uptime 未变、服务正常。未复现，优先等 timer。

### 14.2 Journald 清理

- **命令**：`journalctl --vacuum-size=200M`
- **结果**：释放 **1016.4M**；`journalctl --disk-usage` 1.1G → **149.6M**；`du -sh /var/log/journal` 1.2G → **150M**。
- **保留**：boot `-1`（2026-11-26 05:38–10:20）与 boot `0`（2026-11-26 10:33–现在）；更早的归档 journal 已删除。
- **磁盘**：21G 已用 / 17G 可用 / 56% → 20G 已用 / 18G 可用 / 54%。
- **服务**：`systemd-journald` active，`NRestarts=0`；ssh/rsyslog/fail2ban/bt/nginx 均 active。
- **未修改**：journald 配置未改，仍无 `SystemMaxUse`；后续会继续增长。若要设上限，需单独批准 `/etc/systemd/journald.conf.d/99-disksentry.conf` 并重启 journald。
- **回滚**：`journalctl --vacuum-size` 永久删除归档 journal，**不可回滚**。详见 `docs/JOURNALD.md`。

### 14.3 HIDS 保留策略

- **官方入口**：`bt_hids_main.set_log()`（面板 `/plugin?action=a&name=bt_hids&s=set_log` 同一方法）。
- **调整**：`log_size` 400MB → 100MB；`log_retention` 7 → 5 天；`log_max_per_day` 7 → 3。
- **结果**：HIDS 数据 675M → **500M**；删除 11-25（26M）与 11-26（150M）日常日志；保留 11-27 至 12-01；`high_log.json` 约 400M 不变（500MB 自截断）；PID 919 未变，服务 active。
- **磁盘**：20G 已用 / 18G 可用 / 54% → **53%**。
- **回滚**：用同一 `set_log` 改回 400MB / 7 / 7；已删除的日常日志不可恢复。详见 `docs/HIDS.md`。

### 14.4 Atop 日志处理

- **官方机制**：`atop.service` 的 `ExecStartPost` / `/usr/share/atop/atop.daily` 使用 `find "$LOGPATH" -name 'atop_*' -mtime +$LOGGENERATIONS -exec rm`。
- **调整**：备份 `/etc/default/atop` → `/root/disksentry-atop-backup-20261201/atop.default`；`LOGGENERATIONS` 28 → **14**。
- **执行**：运行与 `atop.service` 完全相同的官方命令（不重启 atop），只删除 `atop_20261101`（225,859,430 字节）。
- **结果**：`/var/log/atop` 422M → **207M**；保留 11-22 至 12-01；释放约 215M；atop PID 206948 未变，服务/定时器 active；磁盘 53%。
- **回滚**：恢复 `/etc/default/atop` 备份；已删除的 `atop_20261101` 不可恢复。详见 `docs/ATOP.md`。

### 14.5 未执行的变更

回收站清理（审查已完成但未删除）、备份验证、旧 pyenv/旧 MySQL 数据、安全复核均**未执行**，等待用户逐项批准。
