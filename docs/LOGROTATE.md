# 日志轮转修复（测试服务器）

> 日期：2026-12-01
> 服务器：`139.196.139.148`（SSH 12272）
> 性质：经用户批准的一次性服务器配置修复；已备份、已 dry-run、已强制轮转验证。

## 1. 问题

`/var/log` 权限是 `drwxrwxr-x root syslog`。logrotate 3.21 要求配置里用 `su` 指定轮转用户/组，否则报：

```text
error: skipping "/var/log/messages" because parent directory has insecure permissions
```

现有 `/etc/logrotate.d/rsyslog` **没有 `su` 指令**，所以 `syslog`、`auth.log`、`kern.log` 等也被跳过。实际表现：

- `/var/log/messages` 136M，且不在任何 logrotate 配置中；
- `/var/log/syslog` 18M + 旧 `.1` 32M；
- `/var/log/auth.log.1` 20M；
- `/www/server/panel/logs/task.log` 47M，无轮转；
- `/var/log/fail2ban.log` 12M，无轮转。

## 2. 修改内容

- 备份原配置：`/root/disksentry-logrotate-backup-20261201/rsyslog.orig`
- 在 `/etc/logrotate.d/rsyslog` 的块内加入：
  ```text
  su root syslog
  ```
- 新增 `/etc/logrotate.d/zz-disksentry-messages`（项目副本：`config/logrotate/zz-disksentry-messages`）：
  - `daily`、`rotate 7`、`compress`、`create 0640 syslog adm`
  - `postrotate /usr/lib/rsyslog/rsyslog-rotate`
- 新增 `/etc/logrotate.d/zz-disksentry-applogs`（项目副本：`config/logrotate/zz-disksentry-applogs`）：
  - `task.log`：`size 20M`、`rotate 5`、`compress`、`copytruncate`
  - `fail2ban.log`：`weekly`、`rotate 4`、`compress`、`copytruncate`、`su root syslog`

没有修改 `/var/log` 目录权限；没有改 rsyslog 的写入规则；没有重启服务。

## 3. 验证结果

- `logrotate -d /etc/logrotate.conf`：无 `error`、无 `insecure permissions`。
- 强制轮转后：

| 文件 | 修复前 | 修复后 |
| --- | --- | --- |
| `/var/log/messages` | 136M | 新文件 11K；`messages.1.gz` 12M |
| `/var/log/syslog` | 18M + `.1` 32M | 新文件 9.1K；`.1` 18M（delaycompress） |
| `/var/log/auth.log` | 1.7M + `.1` 20M | 新文件 3.6K；`.1` 1.7M |
| `/var/log/fail2ban.log` | 12M | 新文件 0；`.1.gz` 899K |
| `panel/logs/task.log` | 47M | 新文件 407B；`.1.gz` 1.9M |

- 磁盘：`/` 使用率 57% → 56%，可用 17G。
- `rsyslog` 在轮转后继续写入 `/var/log/messages`、`/var/log/syslog`（3 秒内大小/mtime 更新）。
- `rsyslog`、`fail2ban`、`bt`、`nginx` 均 `active`。
- 下一次 `logrotate.timer`：2026-12-02 00:00。

## 4. 回滚

```bash
cp -a /root/disksentry-logrotate-backup-20261201/rsyslog.orig /etc/logrotate.d/rsyslog
rm -f /etc/logrotate.d/zz-disksentry-messages /etc/logrotate.d/zz-disksentry-applogs
logrotate -d /etc/logrotate.conf
```

无需重启服务。

## 5. 注意事项

- **不要**为了绕过报错去 `chmod 755 /var/log`；正确做法是 `su root syslog`。
- `messages` 配置没有 `delaycompress`，因为 `postrotate` 会通知 rsyslog 重新打开文件；`syslog/auth` 沿用原有 `delaycompress`，`.1` 会在下一轮压缩。
- 强制轮转 `/etc/logrotate.d/rsyslog` 时 SSH 连接曾断开一次；重连后 uptime 未变、服务正常，未重启。推断为 rsyslog-rotate/HUP 或网络瞬断，未复现；避免在关键会话中强制轮转，优先等 timer。
- `task.log`/`fail2ban.log` 使用 `copytruncate`，保留原 inode/权限，适合持续写入的进程。
