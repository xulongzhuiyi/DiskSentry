# Journald 清理记录（测试服务器）

> 日期：2026-12-01
> 服务器：`139.196.139.148`（SSH 12272）
> 性质：经用户批准的 journald 归档清理；使用原生 `journalctl --vacuum-size`，未改 journald 配置。

## 1. 清理前

| 项目 | 值 |
| --- | --- |
| `journalctl --disk-usage` | 1.1G |
| `du -sh /var/log/journal` | 1.2G |
| 保留 boots | 5 个（2026-07-11 至 2026-12-01） |
| 磁盘 | 21G 已用 / 17G 可用 / 56% |
| journald | active；无 `/etc/systemd/journald.conf.d`，`journald.conf` 无显式 `SystemMaxUse/MaxRetentionSec` |

## 2. 执行

```bash
journalctl --vacuum-size=200M
```

## 3. 清理后

| 项目 | 值 |
| --- | --- |
| 释放 | **1016.4M**（归档 journal） |
| `journalctl --disk-usage` | 149.6M |
| `du -sh /var/log/journal` | 150M |
| 保留 boots | `-1`（2026-11-26 05:38–10:20）和 `0`（2026-11-26 10:33–现在） |
| 磁盘 | 20G 已用 / 18G 可用 / 54% |
| journald | active，`NRestarts=0` |
| 其他服务 | ssh、rsyslog、fail2ban、bt、nginx 均 active |

## 4. 注意事项

- `journalctl --vacuum-size` **永久删除**归档 journal；本次删除了 2026-11-26 之前的历史，无法回滚。
- 当前 journal 为 149.6M，低于 200M 目标；后续会继续增长，因为 journald 仍无显式上限。
- 若要防止再次增长，可单独批准创建 `/etc/systemd/journald.conf.d/99-disksentry.conf`：
  ```ini
  [Journal]
  SystemMaxUse=300M
  MaxRetentionSec=14day
  ```
  应用需要重启 `systemd-journald`（或重启主机），本轮**未执行**。
- 不要直接删除 `/var/log/journal` 下的文件；使用 `journalctl --vacuum-size` / `--vacuum-time`。
- DiskSentry 已把 `/var/log/journal` 列为保护路径，清理候选不会命中它。

## 5. 验证命令

```bash
journalctl --disk-usage
du -sh /var/log/journal
journalctl --list-boots --no-pager | tail -5
systemctl is-active systemd-journald
df -h /
```
