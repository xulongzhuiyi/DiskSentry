#!/usr/bin/env bash
# DiskSentry Stage 0 只读审计脚本（由用户在测试服务器上手动执行）
#
# 安全声明：
#   - 只使用读取/统计命令：lsb_release、uname、df、findmnt、du、find、systemctl show/list。
#   - 不安装、不修改、不删除、不移动、不重启、不创建计划任务。
#   - 不读取文件内容；find 只输出元数据。
#   - 不输出环境变量、密钥、数据库口令或服务配置内容。
#
# 用法：
#   bash audit-readonly.sh > disksentry-audit.txt 2>&1
# 然后把 disksentry-audit.txt 提供给开发方。请先自行检查是否包含敏感路径。
#
# 说明：find / 可能较慢；已加 timeout 与 -xdev，避免跨挂载与无限扫描。

set -u
export LC_ALL=C
TMO=${TMO:-120}

section() { printf '\n===== %s =====\n' "$1"; }

section "OS / KERNEL"
lsb_release -a 2>/dev/null || cat /etc/os-release 2>/dev/null
uname -a
uptime
printf 'date: '; date -Is

section "DISK / FILESYSTEM"
df -hT -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null || df -hT
printf '\ninodes:\n'
df -i -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null || df -i

section "MOUNTS (read-only)"
findmnt -rn -o TARGET,FSTYPE,SOURCE,OPTIONS 2>/dev/null | head -80

section "TOP-LEVEL DIR SIZES"
timeout "$TMO" du -xhd1 / 2>/dev/null | sort -rh | head -30

section "TOP DIR SIZES (/var /www /home /opt /srv)"
for d in /var /www /home /opt /srv /data /mnt; do
  [ -d "$d" ] || continue
  printf '\n-- %s --\n' "$d"
  timeout "$TMO" du -xhd1 "$d" 2>/dev/null | sort -rh | head -25
done

section "VAR LOG / BACKUP / HIDS / PANEL"
for d in /var/log /www/backup /www/server/panel/backup /www/server/panel/data/hids_data /www/cache; do
  [ -d "$d" ] || continue
  printf '\n-- %s --\n' "$d"
  timeout "$TMO" du -xhd2 "$d" 2>/dev/null | sort -rh | head -25
done

section "LARGEST FILES (>100M, metadata only)"
timeout "$TMO" find / -xdev -type f -size +100M \
  -printf '%s\t%TY-%Tm-%Td %TH:%TM\t%p\n' 2>/dev/null | sort -rn | head -50

section "FILE TYPE SUMMARY (top extensions, metadata only)"
timeout "$TMO" find / -xdev -type f -printf '%f\n' 2>/dev/null \
  | awk -F. 'NF>1{print tolower($NF)} NF==1{print "(none)"}' \
  | sort | uniq -c | sort -rn | head -40

section "MTIME DISTRIBUTION (files older/newer buckets)"
printf 'total files: '; timeout "$TMO" find / -xdev -type f 2>/dev/null | wc -l
for d in 7 30 90 180 365; do
  printf 'mtime > %s days: ' "$d"
  timeout "$TMO" find / -xdev -type f -mtime +"$d" 2>/dev/null | wc -l
done

section "SERVICES (running, names only)"
systemctl list-units --type=service --state=running --no-pager 2>/dev/null | head -50

section "TIMERS / CRON (read-only)"
systemctl list-timers --all --no-pager 2>/dev/null | head -40
printf '\ncrontab (current user):\n'
crontab -l 2>/dev/null | sed -E 's/(PASS|TOKEN|SECRET|KEY)=.*/\1=[REDACTED]/I' | head -40
printf '\n/etc/cron.d (names only):\n'
ls -1 /etc/cron.d 2>/dev/null | head -40

section "LOG / BACKUP / HIDS POLICY (read-only)"
printf '\n-- logrotate config names --\n'
ls -1 /etc/logrotate.d 2>/dev/null | head -40
printf '\n-- journald disk usage --\n'
journalctl --disk-usage 2>/dev/null
printf '\n-- systemd-tmpfiles policy files --\n'
ls -1 /etc/tmpfiles.d 2>/dev/null | head -40

section "PYTHON / SERVICES PRESENCE (commands only)"
for c in python3 mysql nginx php redis-server fail2ban-client hids; do
  printf '%s: ' "$c"
  command -v "$c" 2>/dev/null || printf 'not-found\n'
done

section "END"
printf 'audit complete. Review for sensitive paths before sharing.\n'
