# Atop 日志处理（测试服务器）

> 日期：2026-12-01
> 服务器：`139.196.139.148`（SSH 12272）
> 性质：经用户批准，调整 atop 保留天数并使用 atop 官方保留命令处理异常大文件；未重启 atop。

## 1. 官方机制

| 项目 | 值 |
| --- | --- |
| 服务 | `atop.service`（`EnvironmentFile=/etc/default/atop`） |
| 日常重启 | `atop-rotate.timer` → `systemctl restart atop.service`，每天 00:00 |
| 配置 | `/etc/default/atop`：`LOGINTERVAL=60`、`LOGGENERATIONS`、`LOGPATH=/var/log/atop` |
| 官方保留命令 | `atop.service` 的 `ExecStartPost=/usr/bin/find "${LOGPATH}" -name "atop_*" -mtime +${LOGGENERATIONS} -exec rm -v {} \;` |
| 备用脚本 | `/usr/share/atop/atop.daily` 内含同一条 `find ... -exec rm`（非 systemd 环境用） |

## 2. 问题

- `/var/log/atop` 422M，11 个文件。
- `atop_20261101` 226M，mtime 2026-11-04 14:25；到 2026-12-01 约 27.4 天，小于默认 `LOGGENERATIONS=28`，所以尚未被官方命令删除。
- 其余日常文件 11-22 至 12-01 约 16–32M。

## 3. 本次调整

- 备份 `/etc/default/atop` → `/root/disksentry-atop-backup-20261201/atop.default`
- `LOGGENERATIONS` 28 → **14**
- 执行与 `atop.service` 完全相同的官方命令（不重启 atop，避免当天日志被覆盖）：
  ```bash
  /usr/bin/find /var/log/atop -name "atop_*" -mtime +14 -exec rm -v {} \;
  ```

## 4. 结果

| 项目 | 调整前 | 调整后 |
| --- | --- | --- |
| `/var/log/atop` | 422M | **207M** |
| 文件数 | 11（含 11-01 异常 226M） | 10（11-22 至 12-01） |
| 释放 | - | **约 215M**（`atop_20261101` 225,859,430 字节） |
| 磁盘 | 20G 已用 / 18G 可用 / 53% | 20G 已用 / 18G 可用 / 53%（可用增加约 215M） |
| atop 进程 | PID 206948 | **PID 206948 未变**（未重启） |
| 服务/定时器 | active | active（`atop.service`、`atop-rotate.timer`） |

保留的日常文件：11-22 至 12-01。下一次 `atop-rotate.timer`：2026-12-02 00:00；届时按 14 天窗口继续清理。

## 5. 为什么选 14 天

- 删除 27 天的 226M 异常文件，保留最近约两周性能历史。
- 若需要更短/更长，修改 `/etc/default/atop` 的 `LOGGENERATIONS` 即可，下一次 00:00 重启生效。
- 不建议直接 `rm` 当天的 `atop_YYYYMMDD`；使用官方 `find` 或 `atop.service` 的 `ExecStartPost`。

## 6. 回滚

- 恢复配置：
  ```bash
  cp -a /root/disksentry-atop-backup-20261201/atop.default /etc/default/atop
  ```
- 已删除的 `atop_20261101` **无法恢复**。
- 无需重启 atop 来恢复配置；下一次 00:00 的 `atop-rotate.timer` 会读取新配置。

## 7. 验证

```bash
cat /etc/default/atop
ls -lh /var/log/atop
du -sh /var/log/atop
pgrep -af "/usr/bin/atop"
systemctl is-active atop.service atop-rotate.timer
df -h /
```
